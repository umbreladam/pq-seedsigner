"""
PROTOTYPE: Pay-to-Merkle-Root (P2MR) transactions, signed with stateless SHRINCS, P-521, or
secp256k1, alone or in hybrids: Waystone's PQC and ECC leaves, and HashCover's
OP_CHECKSHRINCS scripts.

For test networks only. The wallet, the transaction checks, and the signing are in the
`p2mr` package, outside of the app. These Views follow psbt_views, whose PSBTParser cannot
read these psbts.
"""
import logging

from seedsigner.compat.l10n import gettext as _
from seedsigner.compat.l10n import ngettext

from seedsigner.gui.constants import FontAwesomeIconConstants, GUIConstants, SeedSignerIconConstants, StatusType
from seedsigner.models.settings import SettingsConstants
from seedsigner.views.psbt_views import PSBTFinalizeView, PSBTOpReturnView, PSBTSignedQRDisplayView
from seedsigner.views.view import (BackStackView, ButtonOption, ButtonOptionWithoutTranslation,
    Destination, MainMenuView, OptionDisabledView, RET_CODE__BACK_BUTTON, View)

logger = logging.getLogger(__name__)



def is_p2mr_available(settings) -> bool:
    return (
        settings.get_value(SettingsConstants.SETTING__P2MR) == SettingsConstants.OPTION__ENABLED
        and settings.get_value(SettingsConstants.SETTING__NETWORK) != SettingsConstants.MAINNET
    )


def is_p2mr_psbt(psbt) -> bool:
    """Whether any input spends a P2MR output: OP_2 and a 32-byte push."""
    for inp in psbt.inputs:
        if inp.witness_utxo is not None and inp.witness_utxo.script_pubkey.data[:2] == b"\x52\x20":
            return True
    return False


def get_wallet(seed):
    """
    The seed's P2MR wallet. It derives each address when it's first needed, which takes
    seconds on the ESP32. So the Seed holds on to the wallet, along with the seed_bytes that
    it came from (a passphrase changes them).

    If the caller needs any new addresses, the first one brings up a loading screen.
    """
    cached = getattr(seed, "p2mr_wallet", None)
    if cached is None or cached[0] != seed.seed_bytes:
        from p2mr.wallet import P2MRWallet
        cached = (seed.seed_bytes, P2MRWallet(seed.seed_bytes))
        seed.p2mr_wallet = cached
    wallet = cached[1]

    def show_loading_screen():
        from seedsigner.gui.lvgl_screen_runner import run_loading_screen
        wallet.on_derive = None
        run_loading_screen(_("Deriving keys..."))

    wallet.on_derive = show_loading_screen
    return wallet


def signature_type_name(signature_type) -> str:
    """Names of signature schemes and proposals: not translated."""
    from p2mr.wallet import SIGNATURE_TYPE_NAMES
    return SIGNATURE_TYPE_NAMES[signature_type]


def change_groups(tx):
    """
    tx.change, with the outputs that pay the same address together: (address, total, count)
    in the order of each address's first output. A coordinator that splits a coin into many
    pays them all to one address.
    """
    groups = []
    for address, amount in tx.change:
        for group in groups:
            if group[0].script_pubkey == address.script_pubkey:
                group[1] += amount
                group[2] += 1
                break
        else:
            groups.append([address, amount, 1])
    return groups


def format_fee_rate(transaction, signature_type) -> str:
    """
    Integer math: MicroPython's floats on the ESP32 have only 32 bits. Two decimals below
    1 sat/vB, where one would hide the difference that matters.
    """
    hundredths = transaction.fee * 100 // transaction.vsize(signature_type)
    if hundredths < 100:
        return "0.%02d sat/vB" % hundredths
    return "%d.%d sat/vB" % (hundredths // 100, hundredths % 100 // 10)



"""****************************************************************************
    Wallet export
****************************************************************************"""
class P2MRWalletView(View):
    EXPORT = ButtonOption("Export wallet", SeedSignerIconConstants.QRCODE)
    ADDRESS = ButtonOption("Show address")

    def __init__(self, seed):
        super().__init__()
        self.seed = seed


    def run(self):
        button_data = [self.EXPORT, self.ADDRESS]
        selected_menu_num = self.run_status_screen(
            status_type=StatusType.WARNING,
            title=_("P2MR Wallet"),
            status_headline=_("Test network only"),
            text=_("Experimental signatures. Never send real bitcoin to this wallet."),
            button_data=button_data,
        )

        if selected_menu_num == RET_CODE__BACK_BUTTON:
            return Destination(BackStackView)

        if button_data[selected_menu_num] == self.EXPORT:
            return Destination(P2MRExportWalletView, view_args=dict(seed=self.seed))
        return Destination(P2MRAddressView, view_args=dict(seed=self.seed))



class P2MRExportWalletView(View):
    """
    The addresses that a coordinator watches this wallet with: each one's Merkle root, and
    none of its keys. There is no xpub, so the export has every address that the
    coordinator can use.
    """
    def __init__(self, seed):
        super().__init__()
        self.seed = seed


    def run(self):
        wallet = get_wallet(self.seed)
        from seedsigner.models.encode_qr import GenericStaticQrEncoder
        self.run_qr_display_screen(qr_encoder=GenericStaticQrEncoder(data=wallet.export()))
        return Destination(BackStackView)



class P2MRAddressView(View):
    def __init__(self, seed):
        super().__init__()
        self.seed = seed


    def run(self):
        from p2mr.wallet import BRANCH__RECEIVE
        address = get_wallet(self.seed).get(BRANCH__RECEIVE, 0)
        network = self.settings.get_value(SettingsConstants.SETTING__NETWORK)
        self.run_screen(
            "seed_sign_message_confirm_address_screen",
            title=_("P2MR Address"),
            # Not a derivation path: these keys have none to show
            derivation_path_label=_("wallet"),
            derivation_path="P2MR",
            address=address.encode(SettingsConstants.map_network_to_embit(network)),
            network=network,
            button_data=[ButtonOption("Done")],
        )
        return Destination(BackStackView)



"""****************************************************************************
    Transaction review and signing
****************************************************************************"""
class P2MRSelectSeedView(View):
    """
    These psbts have no fingerprints, so unlike in PSBTSelectSeedView there is no cheap way
    to mark the seeds that can't sign. P2MROverviewView finds out.
    """
    SCAN_SEED = ButtonOption("Scan a seed", SeedSignerIconConstants.QRCODE)
    TYPE_12WORD = ButtonOption("Enter 12-word seed", FontAwesomeIconConstants.KEYBOARD)
    TYPE_24WORD = ButtonOption("Enter 24-word seed", FontAwesomeIconConstants.KEYBOARD)

    def __init__(self):
        super().__init__()
        if self.settings.get_value(SettingsConstants.SETTING__P2MR) == SettingsConstants.OPTION__DISABLED:
            self.set_redirect(Destination(OptionDisabledView, view_args=dict(settings_attr=SettingsConstants.SETTING__P2MR)))
        elif not is_p2mr_available(self.settings):
            self.set_redirect(Destination(P2MRErrorView, view_args=dict(error="mainnet"), clear_history=True))


    def run(self):
        from seedsigner.controller import Controller
        if self.controller.psbt_seed:
            # The scan started from a seed's own menu
            return Destination(P2MROverviewView, skip_current_view=True)

        seeds = self.controller.storage.seeds
        network = self.settings.get_value(SettingsConstants.SETTING__NETWORK)
        button_data = [ButtonOption(seed.get_fingerprint(network), SeedSignerIconConstants.FINGERPRINT) for seed in seeds]
        button_data += [self.SCAN_SEED, self.TYPE_12WORD, self.TYPE_24WORD]

        selected_menu_num = self.run_button_list_screen(
            title=_("Select Signer"),
            is_button_text_centered=False,
            button_data=button_data,
        )

        if selected_menu_num == RET_CODE__BACK_BUTTON:
            return Destination(BackStackView)

        if selected_menu_num < len(seeds):
            self.controller.psbt_seed = seeds[selected_menu_num]
            return Destination(P2MROverviewView)

        # Load a seed, after which SeedOptionsView returns to this flow
        self.controller.resume_main_flow = Controller.FLOW__PSBT
        if button_data[selected_menu_num] == self.SCAN_SEED:
            from seedsigner.views.scan_views import ScanSeedQRView
            return Destination(ScanSeedQRView)

        from seedsigner.views.seed_views import SeedMnemonicEntryView
        num_words = 12 if button_data[selected_menu_num] == self.TYPE_12WORD else 24
        self.controller.storage.init_pending_mnemonic(num_words=num_words)
        return Destination(SeedMnemonicEntryView)



class P2MROverviewView(View):
    def __init__(self):
        super().__init__()
        from p2mr import transaction

        wallet = get_wallet(self.controller.psbt_seed)
        existing = self.controller.psbt_parser
        if existing is not None and existing.wallet is wallet:
            return

        network = self.settings.get_value(SettingsConstants.SETTING__NETWORK)
        try:
            tx = transaction.P2MRTransaction(self.controller.psbt, wallet, SettingsConstants.map_network_to_embit(network))
            if tx.has_scripts_without_address:
                # The review screens could not show these in full
                raise transaction.P2MRError("Output without an address")
            self.controller.psbt_parser = tx
        except transaction.P2MRNotOurInputError:
            self.set_redirect(Destination(P2MRWrongSeedView, skip_current_view=True))
        except transaction.P2MRNotOurChangeError:
            self.set_redirect(Destination(P2MRErrorView, view_args=dict(error="change"), clear_history=True))
        except transaction.P2MRError as e:
            logger.info("P2MR psbt refused: %s %s", type(e).__name__, e)
            self.set_redirect(Destination(P2MRErrorView, view_args=dict(error="unsupported"), clear_history=True))


    def run(self):
        from seedsigner.gui.lvgl_config import btc_amount_from_sats
        from seedsigner.models.threads import ModulePreloadThread
        # The signed psbt's QR encoder, as in PSBTOverviewView
        ModulePreloadThread('seedsigner.models.encode_qr').start()

        tx = self.controller.psbt_parser
        selected_menu_num = self.run_screen(
            "psbt_overview_screen",
            title=_("Review Transaction"),
            button_data=[ButtonOption("Review details")],
            btc_amount=btc_amount_from_sats(tx.spend_amount if tx.destinations else tx.change_amount),
            num_inputs=len(tx.tx.vin),
            num_self_transfer_outputs=0 if tx.destinations else len(tx.change),
            num_change_outputs=len(tx.change) if tx.destinations else 0,
            destination_addresses=[address for address, amount in tx.destinations],
            has_op_return=tx.op_return_data is not None,
            labels={
                "one_input": _("1 input"),
                "input_n": _("input {}"),
                "ellipsis_series": _("[ ... ]"),
                "recipient_n": _("recipient {}"),
                "recipient_1": _("recipient 1"),
                "recipient_singular": _("recipient"),
                "self_transfer": _("self-transfer"),
                "fee": _("fee"),
                "op_return": _("OP_RETURN"),
                "change": _("change"),
            },
        )

        if selected_menu_num == RET_CODE__BACK_BUTTON:
            self.controller.psbt_seed = None
            self.controller.psbt_parser = None
            return Destination(BackStackView)

        if not tx.change:
            return Destination(P2MRNoChangeWarningView)
        return Destination(P2MRMathView)



class P2MRNoChangeWarningView(View):
    def run(self):
        selected_menu_num = self.run_status_screen(
            status_type=StatusType.WARNING,
            status_headline=_("Full Spend!"),
            text=_("This transaction spends its entire input value. No change is coming back to your wallet."),
            button_data=[ButtonOption("Continue")],
        )
        if selected_menu_num == RET_CODE__BACK_BUTTON:
            return Destination(BackStackView)
        return Destination(P2MRMathView, skip_current_view=True)



class P2MRMathView(View):
    def run(self):
        from seedsigner.gui.lvgl_config import format_btc, format_sats
        tx = self.controller.psbt_parser

        # As in PSBTMathView: the fee stays in sats in btc mode
        is_btc = tx.input_amount > 1_000_000
        format_amount = format_btc if is_btc else format_sats
        selected_menu_num = self.run_screen(
            "psbt_math_screen",
            title=_("Transaction Math"),
            button_data=[ButtonOption("Review recipients" if tx.destinations else "Next")],
            denomination="btc" if is_btc else "sats",
            num_recipients=len(tx.destinations),
            amounts={
                "input": format_amount(tx.input_amount),
                "spend": format_amount(tx.spend_amount),
                "fee": str(tx.fee) if is_btc else format_sats(tx.fee),
                "change": format_amount(tx.change_amount),
            },
            labels={
                "inputs": ngettext("input", "inputs", len(tx.tx.vin)),
                "recipients": ngettext("recipient", "recipients", len(tx.destinations)),
                "fee": _("fee"),
                "change": _("{} change").format(_("btc") if is_btc else _("sats")),
            },
        )
        if selected_menu_num == RET_CODE__BACK_BUTTON:
            return Destination(BackStackView)
        if tx.destinations:
            return Destination(P2MRAddressDetailsView, view_args=dict(address_num=0))
        return Destination(P2MRChangeDetailsView, view_args=dict(change_num=0))



class P2MRAddressDetailsView(View):
    def __init__(self, address_num):
        super().__init__()
        self.address_num = address_num


    def run(self):
        from seedsigner.gui.lvgl_config import btc_amount_from_sats
        tx = self.controller.psbt_parser
        address, amount = tx.destinations[self.address_num]
        is_last = self.address_num == len(tx.destinations) - 1

        title = _("Will Send")
        if len(tx.destinations) > 1:
            title += f" (#{self.address_num + 1})"

        selected_menu_num = self.run_screen(
            "psbt_address_details_screen",
            title=title,
            button_data=[ButtonOption("Next" if is_last else "Next recipient")],
            address=address,
            network=self.settings.get_value(SettingsConstants.SETTING__NETWORK),
            btc_amount=btc_amount_from_sats(amount),
        )
        if selected_menu_num == RET_CODE__BACK_BUTTON:
            return Destination(BackStackView)
        if not is_last:
            return Destination(P2MRAddressDetailsView, view_args=dict(address_num=self.address_num + 1))
        if tx.change:
            return Destination(P2MRChangeDetailsView, view_args=dict(change_num=0))
        return Destination(P2MROpReturnView if tx.op_return_data else P2MRFinalizeView)



class P2MRChangeDetailsView(View):
    """
    P2MRTransaction counts an output as change only if its script equals the one derived from
    the seed, so there is nothing left to verify here.
    """
    def __init__(self, change_num):
        super().__init__()
        self.change_num = change_num


    def run(self):
        from p2mr.wallet import BRANCH__CHANGE
        from seedsigner.gui.lvgl_config import btc_amount_from_sats
        tx = self.controller.psbt_parser
        groups = change_groups(tx)
        address, amount, count = groups[self.change_num]
        address_type = _("change address") if address.branch == BRANCH__CHANGE else _("receive address")
        address_type_label = f"{address_type} {_('#')}{address.index}"
        if count > 1:
            # TRANSLATOR_NOTE: The number of outputs that pay one address (e.g. "receive address #0, 10 outputs")
            address_type_label += ", " + ngettext("{} output", "{} outputs", count).format(count)
        network = self.settings.get_value(SettingsConstants.SETTING__NETWORK)
        selected_menu_num = self.run_screen(
            "psbt_change_details_screen",
            title=_("Your Change") if tx.destinations else _("Self-Transfer"),
            button_data=[ButtonOption("Next")],
            address=address.encode(SettingsConstants.map_network_to_embit(network)),
            network=network,
            btc_amount=btc_amount_from_sats(amount),
            # As in PSBTChangeDetailsView
            address_type_label=address_type_label,
            is_verified=True,
            verified_text=_("Address verified!"),
        )
        if selected_menu_num == RET_CODE__BACK_BUTTON:
            return Destination(BackStackView)
        if self.change_num < len(groups) - 1:
            return Destination(P2MRChangeDetailsView, view_args=dict(change_num=self.change_num + 1))
        return Destination(P2MROpReturnView if tx.op_return_data else P2MRFinalizeView)



class P2MROpReturnView(PSBTOpReturnView):
    """The app's own OP_RETURN screen, on the way to this flow's final approval."""
    def run(self):
        destination = super().run()
        if destination.View_cls == PSBTFinalizeView:
            return Destination(P2MRFinalizeView)
        return destination



class P2MRFinalizeView(View):
    """
    The choice of signature type, when the psbt allows more than one. A coordinator that has
    settled on a type includes only that type's script, and then there is nothing to choose.
    """
    @staticmethod
    def button(signature_type):
        return ButtonOptionWithoutTranslation(signature_type_name(signature_type))


    def run(self):
        types = self.controller.psbt_parser.signature_types
        if len(types) == 1:
            return Destination(P2MRApproveView, view_args=dict(signature_type=types[0]), skip_current_view=True)

        selected_menu_num = self.run_button_list_screen(
            title=_("Sign With"),
            is_button_text_centered=False,
            button_data=[self.button(t) for t in types],
        )
        if selected_menu_num == RET_CODE__BACK_BUTTON:
            return Destination(BackStackView)
        return Destination(P2MRApproveView, view_args=dict(signature_type=types[selected_menu_num]))



class P2MRApproveView(View):
    """
    The final approval: the signature type, the size of all of the signatures that the
    transaction will carry, and the fee rate that they leave. Each type's signatures have a
    fixed size, so both are exact.
    """
    APPROVE = ButtonOption("Approve transaction")

    def __init__(self, signature_type):
        super().__init__()
        self.signature_type = signature_type


    def run(self):
        # Comma-grouped digits
        from seedsigner.gui.lvgl_config import format_sats
        tx = self.controller.psbt_parser
        inputs = len(tx.tx.vin)
        size = format_sats(tx.signature_size(self.signature_type) * inputs)
        # All of a hybrid's parts on all of the inputs, in one line that fits a 240 px screen
        if len(tx.schemes(self.signature_type)) * inputs > 1:
            # TRANSLATOR_NOTE: The size of all of the transaction's signatures (e.g. "Signatures: 5,974 bytes")
            size_text = _("Signatures: {} bytes").format(size)
        else:
            # TRANSLATOR_NOTE: The size of the transaction's one signature (e.g. "Signature: 132 bytes")
            size_text = _("Signature: {} bytes").format(size)
        # TRANSLATOR_NOTE: Inserts the fee rate that the signatures leave (e.g. "Fee rate: 1.0 sat/vB")
        fee_text = _("Fee rate: {}").format(format_fee_rate(tx, self.signature_type))

        selected_menu_num = self.run_status_screen(
            status_type=StatusType.CUSTOM,
            icon=SeedSignerIconConstants.SIGN,
            icon_color=GUIConstants.INFO_COLOR,
            title=_("Sign Transaction"),
            text="\n".join([signature_type_name(self.signature_type), size_text, fee_text]),
            button_data=[self.APPROVE],
        )
        if selected_menu_num == RET_CODE__BACK_BUTTON:
            return Destination(BackStackView)

        if tx.is_fee_too_low(self.signature_type):
            return Destination(P2MRLowFeeView, view_args=dict(signature_type=self.signature_type))
        return Destination(P2MRSignView, view_args=dict(signature_type=self.signature_type))



class P2MRLowFeeView(View):
    GO_BACK = ButtonOption("Go back")
    SIGN_ANYWAY = ButtonOption("Sign anyway")

    def __init__(self, signature_type):
        super().__init__()
        self.signature_type = signature_type


    def run(self):
        button_data = [self.GO_BACK, self.SIGN_ANYWAY]
        selected_menu_num = self.run_status_screen(
            status_type=StatusType.WARNING,
            title=_("Low Fee"),
            status_headline=_("Fee too low"),
            # TRANSLATOR_NOTE: Inserts a signature type and a fee rate (e.g. "With SHRINCS, it pays only 0.12 sat/vB.")
            text=_("With {}, it pays only {}. Nodes will not relay the transaction.").format(
                signature_type_name(self.signature_type),
                format_fee_rate(self.controller.psbt_parser, self.signature_type),
            ),
            button_data=button_data,
        )
        if selected_menu_num == RET_CODE__BACK_BUTTON or button_data[selected_menu_num] == self.GO_BACK:
            return Destination(BackStackView)
        return Destination(P2MRSignView, view_args=dict(signature_type=self.signature_type), skip_current_view=True)



class P2MRSignView(View):
    """
    Signs, showing a checklist of the schemes: the elliptic curves' signatures first, which
    take a moment, then SHRINCS's, with a progress bar. Each scheme signs every input before
    the next one starts. Has no Screen of its own, so it's always a redirect.
    """
    def __init__(self, signature_type):
        super().__init__()
        self.signature_type = signature_type


    def run(self):
        from p2mr.wallet import SCHEME__SHRINCS
        from seedsigner.gui.lvgl_screen_runner import (run_loading_screen, set_loading_screen_progress,
            set_loading_screen_step)

        tx = self.controller.psbt_parser
        schemes = tx.schemes(self.signature_type)
        shown = 0
        checked = 0

        def show_progress(step, permille):
            # SHRINCS's bar moves one percent at a time, across all of the inputs
            nonlocal shown, checked
            if schemes[step] == SCHEME__SHRINCS and permille // 10 > shown:
                shown = permille // 10
                set_loading_screen_progress(shown)
            # A scheme's last signature can report 1000 before the scheme does
            if permille >= 1000 and step + 1 > checked:
                checked = step + 1
                set_loading_screen_step(checked)

        # P-521 and secp256k1 take a few ms on the ESP32-P4, too short for a progress bar to
        # show: a checklist alone, with no bar. Names of schemes are not translated.
        has_progress = SCHEME__SHRINCS in schemes
        run_loading_screen(_("Signing..."), progress=0 if has_progress else None, steps=list(schemes))
        self.controller.psbt = tx.sign(self.signature_type, show_progress)
        return Destination(PSBTSignedQRDisplayView, clear_history=True)



class P2MRWrongSeedView(View):
    SELECT_DIFF_SEED = ButtonOption("Select different seed")

    def run(self):
        selected_menu_num = self.run_status_screen(
            status_type=StatusType.WARNING,
            status_headline=_("Wrong seed"),
            text=_("This transaction does not spend from this seed's P2MR wallet."),
            button_data=[self.SELECT_DIFF_SEED],
        )
        self.controller.psbt_seed = None
        if selected_menu_num == RET_CODE__BACK_BUTTON:
            return Destination(BackStackView)
        return Destination(P2MRSelectSeedView, clear_history=True)



class P2MRErrorView(View):
    def __init__(self, error):
        super().__init__()
        self.error = error


    def run(self):
        if self.error == "change":
            status_type = StatusType.DIRE_WARNING
            headline = _("Suspicious Transaction")
            text = _("Its change goes to an address that does not belong to your wallet.")
        elif self.error == "mainnet":
            status_type = StatusType.WARNING
            headline = _("Test network only")
            text = _("Change the Bitcoin network in Settings to sign P2MR transactions.")
        else:
            status_type = StatusType.WARNING
            headline = _("Unsupported Transaction")
            text = _("This P2MR transaction is incomplete or uses unsupported options.")

        self.run_status_screen(
            status_type=status_type,
            status_headline=headline,
            text=text,
            show_back_button=False,
            button_data=[ButtonOption("Back to Main Menu")],
        )
        return Destination(MainMenuView, clear_history=True)
