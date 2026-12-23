"""PROTOTYPE: P2MR flows. Needs the prototype's `p2mr` package and its desktop library."""
import pytest

pytest.importorskip("p2mr")

from base import FlowTest, FlowStep
from embit.psbt import PSBT
from embit.script import Script
from embit.transaction import Transaction, TransactionInput, TransactionOutput
from embit.util import secp256k1

from p2mr import native, transaction
from p2mr.wallet import (
    BRANCH__CHANGE,
    BRANCH__RECEIVE,
    SCHEME__P521,
    SCHEME__SECP256K1,
    SCHEME__SHRINCS,
    SCHEME_SIGNATURE_SIZE,
    SIGHASH_DEFAULT,
    SIGNATURE_TYPE__HASHCOVER_SECP256K1,
    SIGNATURE_TYPE__HASHCOVER_SHRINCS,
    SIGNATURE_TYPE__HASHCOVER_SHRINCS_SECP256K1,
    SIGNATURE_TYPE__P521,
    SIGNATURE_TYPE__P521_SECP256K1,
    SIGNATURE_TYPE__SHRINCS,
    SIGNATURE_TYPE__SHRINCS_P521,
    SIGNATURE_TYPE__SHRINCS_P521_SECP256K1,
    SIGNATURE_TYPES,
    P2MRWallet,
)
from seedsigner.models.seed import Seed
from seedsigner.models.settings import SettingsConstants
from seedsigner.views import p2mr_views, psbt_views, scan_views, seed_views
from seedsigner.views.view import MainMenuView, OptionDisabledView, RET_CODE__BACK_BUTTON

MNEMONIC = ["abandon"] * 11 + ["about"]
OTHER_MNEMONIC = ["zoo"] * 11 + ["wrong"]
# 1 sat/vB with the largest signatures, Waystone SHRINCS + P-521 + secp256k1, on one input
FEE = 1683



class TestP2MRFlows(FlowTest):
    def setup_method(self):
        super().setup_method()
        self.seed = Seed(MNEMONIC)
        self.wallet = P2MRWallet(self.seed.seed_bytes)
        self.address = self.wallet.get(BRANCH__RECEIVE, 0)


    def load_seed(self, mnemonic=None):
        self.controller.storage.set_pending_seed(Seed(mnemonic or MNEMONIC))
        self.controller.storage.finalize_pending_seed()


    def make_psbt(self, fee=FEE, leaves=SIGNATURE_TYPES, change=((BRANCH__CHANGE, 0),), inputs=1):
        """
        leaves has the signature types offered. change has the (branch, index) of each
        address that gets an equal part of it. Each input has 200,000 sats.
        """
        total = 200_000 * inputs
        vout = [TransactionOutput(150_000 if change else total - fee, Script(b"\x00\x14" + b"\x07" * 20))]
        for number in change:
            vout.append(TransactionOutput((total - 150_000 - fee) // len(change), self.wallet.get(*number).script_pubkey))
        vin = [TransactionInput(bytes([i + 1]) * 32, 0) for i in range(inputs)]
        psbt = PSBT(Transaction(version=2, vin=vin, vout=vout, locktime=0))
        for inp in psbt.inputs:
            inp.witness_utxo = TransactionOutput(200_000, self.address.script_pubkey)
            inp.unknown = {transaction.PSBT_SIGNATURE_TYPES: transaction.signature_types_value(leaves)}
        for output, (branch, index) in zip(psbt.outputs[1:], change):
            output.unknown = {transaction.PSBT_ADDRESS_NUMBER: bytes([branch]) + index.to_bytes(4, "little")}
        return psbt


    def add_op_return(self, psbt, script, value=0):
        from embit.psbt import OutputScope
        psbt.outputs.append(OutputScope(vout=TransactionOutput(value, Script(script))))
        return psbt


    def scan(self, psbt):
        """Stands in for the camera: base64 reaches the same routing as an animated QR."""
        from binascii import b2a_base64
        return lambda view: view.decoder.add_data(b2a_base64(psbt.serialize()).decode().strip())


    def review_steps(self):
        return [
            FlowStep(p2mr_views.P2MROverviewView, screen_return_value=0),
            FlowStep(p2mr_views.P2MRMathView, screen_return_value=0),
            FlowStep(p2mr_views.P2MRAddressDetailsView, screen_return_value=0),
            FlowStep(p2mr_views.P2MRChangeDetailsView, screen_return_value=0),
        ]


    def assert_signed(self, psbt, signature_type):
        """
        Every input has the leaf's script under its control block, and one signature
        field for each of the leaf's keys. Each part of a hybrid signs the transaction and
        the parts before it. The signed psbt is gone from the Controller by the end, so this
        runs before that.
        """
        leaf = self.address.leaf(signature_type)
        tx = transaction.P2MRTransaction(psbt, self.wallet, "test")

        def verify(scheme, key, msg, part, shrincs_context):
            if scheme == SCHEME__SECP256K1:
                point = secp256k1.ec_pubkey_parse(b"\x02" + key)
                return secp256k1.schnorrsig_verify(part, msg, secp256k1.xonly_pubkey_from_pubkey(point)[0])
            if scheme == SCHEME__P521:
                return native.p521_verify(key, msg, part)
            return native.shrincs_verify(key, msg, part, shrincs_context)

        def check(view):
            assert len(self.controller.psbt.inputs) == len(psbt.inputs)
            for i, inp in enumerate(self.controller.psbt.inputs):
                leaf_field = transaction.PSBT_LEAF_SCRIPT_PREFIX + leaf.control_block
                fields = dict((transaction.PSBT_SIGNATURE_PREFIX + item.key + leaf.hash, item) for item in leaf.items)
                assert sorted(inp.unknown) == sorted(list(fields) + [leaf_field])
                assert inp.unknown[leaf_field] == leaf.script
                for key, item in fields.items():
                    sig = inp.unknown[key]
                    assert len(sig) == item.size
                    signed = tx.sighash(i, leaf, item)
                    for scheme in item.schemes:
                        part, sig = sig[: SCHEME_SIGNATURE_SIZE[scheme]], sig[SCHEME_SIGNATURE_SIZE[scheme] :]
                        pubkey = item.signer(scheme).pubkey
                        assert verify(scheme, pubkey, signed, part, item.shrincs_context), scheme
                        signed += part
                    assert sig == (b"" if item.hash_type == SIGHASH_DEFAULT else bytes([item.hash_type]))
            self.checked = True
        return check


    def sign_steps(self, signature_type, offered=True):
        """From the choice of signature type to the signed psbt's QR code."""
        Finalize = p2mr_views.P2MRFinalizeView
        if offered:
            choice = FlowStep(Finalize, button_data_selection=Finalize.button(signature_type))
        else:
            choice = FlowStep(Finalize, is_redirect=True)
        return [
            choice,
            FlowStep(p2mr_views.P2MRApproveView, button_data_selection=p2mr_views.P2MRApproveView.APPROVE),
            FlowStep(p2mr_views.P2MRSignView, is_redirect=True),
        ]


    def test_on_by_default(self):
        """The experimental build needs no setup. The other tests here rely on it too."""
        assert p2mr_views.is_p2mr_available(self.settings)


    def test_one_type_offered(self):
        """A coordinator that settled on a type: straight to the approval."""
        for signature_type in SIGNATURE_TYPES:
            self.setup_method()
            self.load_seed()
            psbt = self.make_psbt(leaves=(signature_type,))
            self.checked = False
            self.run_sequence(
                [
                    FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
                    FlowStep(scan_views.ScanView, before_run=self.scan(psbt)),
                    FlowStep(p2mr_views.P2MRSelectSeedView, screen_return_value=0),
                ]
                + self.review_steps()
                + self.sign_steps(signature_type, offered=False)
                + [
                    FlowStep(psbt_views.PSBTSignedQRDisplayView, before_run=self.assert_signed(psbt, signature_type)),
                    FlowStep(MainMenuView),
                ]
            )
            assert self.checked


    def test_all_types_offered(self):
        """The names alone, in the wallet's order, and every one signs. Three inputs."""
        names = []

        def record(view):
            run_button_list_screen = view.run_button_list_screen

            def recorder(**kwargs):
                names.append([button.button_label for button in kwargs["button_data"]])
                return run_button_list_screen(**kwargs)
            view.run_button_list_screen = recorder

        for signature_type in SIGNATURE_TYPES:
            self.setup_method()
            self.load_seed()
            psbt = self.make_psbt(fee=3 * FEE, inputs=3)
            self.checked = False
            steps = self.sign_steps(signature_type)
            steps[0].before_run = record
            self.run_sequence(
                [
                    FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
                    FlowStep(scan_views.ScanView, before_run=self.scan(psbt)),
                    FlowStep(p2mr_views.P2MRSelectSeedView, screen_return_value=0),
                ]
                + self.review_steps()
                + steps
                + [
                    FlowStep(psbt_views.PSBTSignedQRDisplayView, before_run=self.assert_signed(psbt, signature_type)),
                    FlowStep(MainMenuView),
                ]
            )
            assert self.checked
        assert names[0] == [
            "Waystone SHRINCS",
            "Waystone SHRINCS + P-521",
            "Waystone SHRINCS + P-521 + secp256k1",
            "Waystone P-521",
            "Waystone P-521 + secp256k1",
            "HashCover SHRINCS",
            "HashCover SHRINCS + secp256k1",
            "HashCover secp256k1",
        ]


    def test_approval(self):
        """
        The size of all of the signatures, a hybrid's parts on every input, and the fee rate
        they leave.
        """
        for signature_type, inputs, expected in (
            (SIGNATURE_TYPE__SHRINCS, 1, "Waystone SHRINCS\nSignature: 5,778 bytes\nFee rate: 1.0 sat/vB"),
            (
                SIGNATURE_TYPE__SHRINCS_P521_SECP256K1,
                1,
                "Waystone SHRINCS + P-521 + secp256k1\nSignatures: 5,974 bytes\nFee rate: 1.0 sat/vB",
            ),
            (SIGNATURE_TYPE__HASHCOVER_SHRINCS, 1, "HashCover SHRINCS\nSignature: 5,777 bytes\nFee rate: 1.0 sat/vB"),
            (SIGNATURE_TYPE__P521, 1, "Waystone P-521\nSignature: 132 bytes\nFee rate: 8.3 sat/vB"),
            (SIGNATURE_TYPE__P521, 2, "Waystone P-521\nSignatures: 264 bytes\nFee rate: 5.3 sat/vB"),
            (
                SIGNATURE_TYPE__HASHCOVER_SHRINCS_SECP256K1,
                2,
                "HashCover SHRINCS + secp256k1\nSignatures: 11,682 bytes\nFee rate: 0.52 sat/vB",
            ),
        ):
            self.setup_method()
            self.load_seed()
            shown = []

            def record(view):
                run_status_screen = view.run_status_screen

                def recorder(**kwargs):
                    shown.append(kwargs["text"])
                    return run_status_screen(**kwargs)
                view.run_status_screen = recorder

            steps = self.sign_steps(signature_type)
            steps[1].before_run = record
            self.run_sequence(
                [
                    FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
                    FlowStep(scan_views.ScanView, before_run=self.scan(self.make_psbt(inputs=inputs))),
                    FlowStep(p2mr_views.P2MRSelectSeedView, screen_return_value=0),
                ]
                + self.review_steps()
                + steps
                + [FlowStep(psbt_views.PSBTSignedQRDisplayView)]
            )
            assert shown == [expected]


    def test_signing_checklist(self):
        """
        A checklist of the schemes, the elliptic curves first: each gets its check mark once
        it has signed every input. SHRINCS's progress bar covers all of the inputs, one
        percent at a time. P-521 and secp256k1 are too quick for a bar.
        """
        from seedsigner.gui import lvgl_screen_runner
        for signature_type, steps in (
            (SIGNATURE_TYPE__SHRINCS, ["SHRINCS"]),
            (SIGNATURE_TYPE__SHRINCS_P521, ["P-521", "SHRINCS"]),
            (SIGNATURE_TYPE__SHRINCS_P521_SECP256K1, ["secp256k1", "P-521", "SHRINCS"]),
            (SIGNATURE_TYPE__P521, ["P-521"]),
            (SIGNATURE_TYPE__P521_SECP256K1, ["secp256k1", "P-521"]),
            (SIGNATURE_TYPE__HASHCOVER_SHRINCS, ["SHRINCS"]),
            (SIGNATURE_TYPE__HASHCOVER_SHRINCS_SECP256K1, ["secp256k1", "SHRINCS"]),
            (SIGNATURE_TYPE__HASHCOVER_SECP256K1, ["secp256k1"]),
        ):
            self.setup_method()
            self.load_seed()
            lvgl_screen_runner.set_loading_screen_progress.reset_mock()
            lvgl_screen_runner.set_loading_screen_step.reset_mock()
            self.run_sequence(
                [
                    FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
                    FlowStep(scan_views.ScanView, before_run=self.scan(self.make_psbt(fee=2 * FEE, inputs=2))),
                    FlowStep(p2mr_views.P2MRSelectSeedView, screen_return_value=0),
                ]
                + self.review_steps()
                + self.sign_steps(signature_type)
                + [FlowStep(psbt_views.PSBTSignedQRDisplayView)]
            )
            has_shrincs = "SHRINCS" in steps
            lvgl_screen_runner.run_loading_screen.assert_called_with(
                "Signing...", progress=0 if has_shrincs else None, steps=steps
            )
            calls = lvgl_screen_runner.set_loading_screen_step.call_args_list
            assert [c.args[0] for c in calls] == list(range(1, len(steps) + 1))
            calls = lvgl_screen_runner.set_loading_screen_progress.call_args_list
            assert [c.args[0] for c in calls] == (list(range(1, 101)) if has_shrincs else [])


    def test_change_screens(self):
        """
        One for each address that gets change, with the kind and number of the address, and
        how many outputs pay it if there are several: a coordinator's split pays them all to
        one address.
        """
        self.load_seed()
        labels = []

        def record(view):
            run_screen = view.run_screen

            def recorder(name, **kwargs):
                labels.append((kwargs["address_type_label"], kwargs["address"], kwargs["btc_amount"]))
                return run_screen(name, **kwargs)
            view.run_screen = recorder

        numbers = ((BRANCH__CHANGE, 7), (BRANCH__RECEIVE, 0), (BRANCH__RECEIVE, 0), (BRANCH__RECEIVE, 0))
        self.run_sequence(
            [
                FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
                FlowStep(scan_views.ScanView, before_run=self.scan(self.make_psbt(change=numbers))),
                FlowStep(p2mr_views.P2MRSelectSeedView, screen_return_value=0),
            ]
            + self.review_steps()[:-1]
            + [
                FlowStep(p2mr_views.P2MRChangeDetailsView, before_run=record, screen_return_value=0),
                FlowStep(p2mr_views.P2MRChangeDetailsView, before_run=record, screen_return_value=0),
                FlowStep(p2mr_views.P2MRFinalizeView),
            ]
        )
        from seedsigner.gui.lvgl_config import btc_amount_from_sats
        part = (50_000 - FEE) // 4
        assert labels == [
            ("change address #7", self.wallet.get(*numbers[0]).encode("test"), btc_amount_from_sats(part)),
            ("receive address #0, 3 outputs", self.address.encode("test"), btc_amount_from_sats(3 * part)),
        ]


    def test_op_return(self):
        """All of the message, on the app's own OP_RETURN screen, and the same one as in the psbt."""
        long_text = "Chancellor on brink of second bailout for banks, and then of a third bailout too"
        for script, change, expected in (
            (b"\x6a\x05Hello", ((BRANCH__CHANGE, 0),), dict(text="Hello")),
            (b"\x6a\x4c\x50" + long_text.encode(), (), dict(text=long_text)),
            (b"\x6a\x02\xff\xfe", ((BRANCH__CHANGE, 0),), dict(hex="fffe", hex_label="raw hex data")),
        ):
            self.setup_method()
            self.load_seed()
            shown = []

            def record(view):
                run_screen = view.run_screen

                def recorder(name, **kwargs):
                    shown.append((name, kwargs))
                    return run_screen(name, **kwargs)
                view.run_screen = recorder

            OpReturn = p2mr_views.P2MROpReturnView
            psbt = self.add_op_return(self.make_psbt(change=change), script)
            steps = self.review_steps()
            if not change:
                steps[1:] = [FlowStep(p2mr_views.P2MRNoChangeWarningView, screen_return_value=0)] + steps[1:-1]
            steps[0].before_run = record
            last_details = p2mr_views.P2MRChangeDetailsView if change else p2mr_views.P2MRAddressDetailsView
            self.run_sequence(
                [
                    FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
                    FlowStep(scan_views.ScanView, before_run=self.scan(psbt)),
                    FlowStep(p2mr_views.P2MRSelectSeedView, screen_return_value=0),
                ]
                + steps
                + [
                    FlowStep(OpReturn, screen_return_value=RET_CODE__BACK_BUTTON),
                    FlowStep(last_details, screen_return_value=0),
                    FlowStep(OpReturn, before_run=record, screen_return_value=0),
                ]
                + self.sign_steps(SIGNATURE_TYPE__P521)
                + [
                    FlowStep(psbt_views.PSBTSignedQRDisplayView),
                ]
            )
            (overview, overview_args), (name, args) = shown
            assert overview == "psbt_overview_screen" and overview_args["has_op_return"]
            assert name == "psbt_op_return_screen"
            assert dict((k, args[k]) for k in ("text", "hex", "hex_label") if k in args) == expected


    def test_loading_screen_only_for_new_keys(self):
        from seedsigner.gui import lvgl_screen_runner
        self.load_seed()
        seed = self.controller.storage.seeds[0]
        lvgl_screen_runner.run_loading_screen.reset_mock()
        for _ in range(2):
            p2mr_views.get_wallet(seed).export()
            lvgl_screen_runner.run_loading_screen.assert_called_once_with("Deriving keys...")


    def test_low_fee_warning(self):
        """A fee that P-521 could use, but too low for SHRINCS."""
        self.load_seed()
        Finalize, Approve, LowFee = p2mr_views.P2MRFinalizeView, p2mr_views.P2MRApproveView, p2mr_views.P2MRLowFeeView
        self.run_sequence(
            [
                FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
                FlowStep(scan_views.ScanView, before_run=self.scan(self.make_psbt(fee=150))),
                FlowStep(p2mr_views.P2MRSelectSeedView, screen_return_value=0),
            ]
            + self.review_steps()
            + [
                FlowStep(Finalize, button_data_selection=Finalize.button(SIGNATURE_TYPE__SHRINCS)),
                FlowStep(Approve, button_data_selection=Approve.APPROVE),
                FlowStep(LowFee, button_data_selection=LowFee.GO_BACK),
                FlowStep(Approve, screen_return_value=RET_CODE__BACK_BUTTON),
            ]
            + self.sign_steps(SIGNATURE_TYPE__P521)
            + [
                FlowStep(psbt_views.PSBTSignedQRDisplayView),
            ]
        )


    def test_seed_loaded_after_the_scan(self):
        def scan_seed(view):
            view.decoder.add_data("0000" * 11 + "0003")

        self.run_sequence([
            FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
            FlowStep(scan_views.ScanView, before_run=self.scan(self.make_psbt())),
            FlowStep(p2mr_views.P2MRSelectSeedView, button_data_selection=p2mr_views.P2MRSelectSeedView.SCAN_SEED),
            FlowStep(scan_views.ScanSeedQRView, before_run=scan_seed),
            FlowStep(seed_views.SeedFinalizeView, button_data_selection=seed_views.SeedFinalizeView.FINALIZE),
            FlowStep(seed_views.SeedOptionsView, is_redirect=True),
            FlowStep(p2mr_views.P2MROverviewView),
        ])


    def test_scan_from_the_seeds_own_menu(self):
        self.load_seed()
        self.run_sequence([
            FlowStep(MainMenuView, button_data_selection=MainMenuView.SEEDS),
            FlowStep(seed_views.SeedsMenuView, screen_return_value=0),
            FlowStep(seed_views.SeedOptionsView, button_data_selection=seed_views.SeedOptionsView.SCAN_PSBT),
            FlowStep(scan_views.ScanPSBTView, before_run=self.scan(self.make_psbt(change=()))),
            FlowStep(p2mr_views.P2MRSelectSeedView, is_redirect=True),
            FlowStep(p2mr_views.P2MROverviewView, screen_return_value=0),
            FlowStep(p2mr_views.P2MRNoChangeWarningView, screen_return_value=0),
            FlowStep(p2mr_views.P2MRMathView, screen_return_value=0),
            FlowStep(p2mr_views.P2MRAddressDetailsView, screen_return_value=0),
            FlowStep(p2mr_views.P2MRFinalizeView),
        ])


    def test_wrong_seed(self):
        self.load_seed(OTHER_MNEMONIC)
        self.load_seed()
        self.run_sequence([
            FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
            FlowStep(scan_views.ScanView, before_run=self.scan(self.make_psbt())),
            FlowStep(p2mr_views.P2MRSelectSeedView, screen_return_value=0),
            FlowStep(p2mr_views.P2MROverviewView, is_redirect=True),
            FlowStep(p2mr_views.P2MRWrongSeedView, screen_return_value=0),
            FlowStep(p2mr_views.P2MRSelectSeedView, screen_return_value=1),
            FlowStep(p2mr_views.P2MROverviewView),
        ])


    def test_refusals(self):
        other = P2MRWallet(Seed(OTHER_MNEMONIC).seed_bytes).get(BRANCH__RECEIVE, 0)
        false_change = self.make_psbt()
        false_change.outputs[1].script_pubkey = other.script_pubkey
        # An OP_RETURN that burns coins
        op_return = self.add_op_return(self.make_psbt(), b"\x6a\x02hi", value=1000)

        for bad_psbt, error in ((false_change, "change"), (op_return, "unsupported")):
            self.setup_method()
            self.load_seed()

            def check(view):
                assert view.error == error

            self.run_sequence([
                FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
                FlowStep(scan_views.ScanView, before_run=self.scan(bad_psbt)),
                FlowStep(p2mr_views.P2MRSelectSeedView, screen_return_value=0),
                FlowStep(p2mr_views.P2MROverviewView, is_redirect=True),
                FlowStep(p2mr_views.P2MRErrorView, before_run=check, screen_return_value=0),
                FlowStep(MainMenuView),
            ])


    def test_disabled_or_on_mainnet(self):
        psbt = self.make_psbt()
        self.settings.set_value(SettingsConstants.SETTING__P2MR, SettingsConstants.OPTION__DISABLED)
        self.run_sequence([
            FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
            FlowStep(scan_views.ScanView, before_run=self.scan(psbt)),
            FlowStep(p2mr_views.P2MRSelectSeedView, is_redirect=True),
            FlowStep(OptionDisabledView),
        ])
        self.settings.set_value(SettingsConstants.SETTING__P2MR, SettingsConstants.OPTION__ENABLED)
        self.settings.set_value(SettingsConstants.SETTING__NETWORK, SettingsConstants.MAINNET)
        self.run_sequence([
            FlowStep(MainMenuView, button_data_selection=MainMenuView.SCAN),
            FlowStep(scan_views.ScanView, before_run=self.scan(psbt)),
            FlowStep(p2mr_views.P2MRSelectSeedView, is_redirect=True),
            FlowStep(p2mr_views.P2MRErrorView),
        ])


    def test_wallet_export(self):
        self.load_seed()
        Options, Wallet = seed_views.SeedOptionsView, p2mr_views.P2MRWalletView
        self.run_sequence([
            FlowStep(MainMenuView, button_data_selection=MainMenuView.SEEDS),
            FlowStep(seed_views.SeedsMenuView, screen_return_value=0),
            FlowStep(Options, button_data_selection=Options.P2MR_WALLET),
            FlowStep(Wallet, button_data_selection=Wallet.EXPORT),
            FlowStep(p2mr_views.P2MRExportWalletView),
            FlowStep(Wallet, button_data_selection=Wallet.ADDRESS),
            FlowStep(p2mr_views.P2MRAddressView, screen_return_value=0),
            FlowStep(Wallet, screen_return_value=RET_CODE__BACK_BUTTON),
            FlowStep(Options),
        ])


    def test_fee_rate_format(self):
        """SHRINCS's transaction has 1,609 vB, HashCover's 1,608, and P-521's 201."""
        for fee, expected in ((1609, "1.0 sat/vB"), (150, "0.09 sat/vB"), (3218, "2.0 sat/vB")):
            tx = transaction.P2MRTransaction(self.make_psbt(fee=fee), self.wallet, "test")
            assert p2mr_views.format_fee_rate(tx, SIGNATURE_TYPE__SHRINCS) == expected
            assert p2mr_views.format_fee_rate(tx, SIGNATURE_TYPE__HASHCOVER_SHRINCS) == expected
        tx = transaction.P2MRTransaction(self.make_psbt(fee=1609), self.wallet, "test")
        assert p2mr_views.format_fee_rate(tx, SIGNATURE_TYPE__P521) == "8.0 sat/vB"
