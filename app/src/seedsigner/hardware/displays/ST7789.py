import spidev
import RPi.GPIO as GPIO
import time
import array
from dataclasses import dataclass

from seedsigner.hardware.displays.display_driver import BaseDisplayDriver



@dataclass
class ST7789(BaseDisplayDriver):
    """
    The original SeedSigner display driver.

    Note that self._width and self._height are provided by the parent DisplayDriver class
    and are set during instantiation via the DisplayDriverFactory.

    class for ST7789  240*240 1.3inch OLED displays.
    """
    def __post_init__(self):
        #Initialize DC RST pin
        self._dc = 22
        self._rst = 13
        self._bl = 18

        GPIO.setmode(GPIO.BOARD)
        GPIO.setwarnings(False)
        GPIO.setup(self._dc,GPIO.OUT)
        GPIO.setup(self._rst,GPIO.OUT)
        GPIO.setup(self._bl,GPIO.OUT)
        GPIO.output(self._bl, GPIO.HIGH)

        #Initialize SPI
        self._spi = spidev.SpiDev(0, 0)
        self._spi.max_speed_hz = 40000000

        self.init()


    """    Write register address and data     """
    def command(self, cmd):
        GPIO.output(self._dc, GPIO.LOW)
        self._spi.writebytes([cmd])

    def data(self, val):
        GPIO.output(self._dc, GPIO.HIGH)
        self._spi.writebytes([val])

    def init(self):
        """Initialize display"""    
        self.reset()

        # 0x78 = 0x70 | 0x08 (BGR bit). The Pi Zero ST7789 panel is BGR-wired, so the
        # BGR bit must be set (matches the native LVGL driver's MADCTL); without it red
        # and blue swap and orange renders blue. Both the PIL and LVGL paths feed the
        # panel R-high RGB565, so the single BGR bit corrects both.
        self.command(0x36)
        self.data(0x78)

        self.command(0x3A) 
        self.data(0x05)

        self.command(0xB2)
        self.data(0x0C)
        self.data(0x0C)
        self.data(0x00)
        self.data(0x33)
        self.data(0x33)

        self.command(0xB7)
        self.data(0x35) 

        # VCOMS/power/gamma below mirror st7789_mpy.py's tone curve, which renders
        # anti-aliased text more legibly on the 240x240 panel. Tradeoff: slightly
        # washed-out orange highlight + brighter gray fills (tune UI colors if needed).
        self.command(0xBB)
        self.data(0x28)

        self.command(0xC0)
        self.data(0x0C)

        self.command(0xC2)
        self.data(0x01)
        self.data(0xFF)

        self.command(0xC3)
        self.data(0x10)   

        self.command(0xC4)
        self.data(0x20)

        self.command(0xC6)
        self.data(0x0F) 

        self.command(0xD0)
        self.data(0xA4)
        self.data(0xA1)

        self.command(0xE0)
        self.data(0xD0)
        self.data(0x00)
        self.data(0x02)
        self.data(0x07)
        self.data(0x0A)
        self.data(0x28)
        self.data(0x32)
        self.data(0x44)
        self.data(0x42)
        self.data(0x06)
        self.data(0x0E)
        self.data(0x12)
        self.data(0x14)
        self.data(0x17)

        self.command(0xE1)
        self.data(0xD0)
        self.data(0x00)
        self.data(0x02)
        self.data(0x07)
        self.data(0x0A)
        self.data(0x28)
        self.data(0x31)
        self.data(0x54)
        self.data(0x47)
        self.data(0x0E)
        self.data(0x1C)
        self.data(0x17)
        self.data(0x1B)
        self.data(0x1E)
        
        self.command(0x21)  # inversion ON; 0x20 = inversion OFF

        self.command(0x11)

        self.command(0x29)

    def reset(self):
        """Reset the display"""
        GPIO.output(self._rst,GPIO.HIGH)
        time.sleep(0.01)
        GPIO.output(self._rst,GPIO.LOW)
        time.sleep(0.01)
        GPIO.output(self._rst,GPIO.HIGH)
        time.sleep(0.01)
        
    def SetWindows(self, Xstart, Ystart, Xend, Yend):
        #set the X coordinates
        self.command(0x2A)
        self.data(0x00)               #Set the horizontal starting point to the high octet
        self.data(Xstart & 0xff)      #Set the horizontal starting point to the low octet
        self.data(0x00)               #Set the horizontal end to the high octet
        self.data((Xend - 1) & 0xff) #Set the horizontal end to the low octet 
        
        #set the Y coordinates
        self.command(0x2B)
        self.data(0x00)
        self.data((Ystart & 0xff))
        self.data(0x00)
        self.data((Yend - 1) & 0xff )

        self.command(0x2C)    
    
    def show_image(self,Image,Xstart,Ystart):
        """Set buffer to value of Python Imaging Library image."""
        """Write display buffer to physical display"""
        imwidth, imheight = Image.size
        if imwidth != self.width or imheight != self.height:
            raise ValueError('Image must be same dimensions as display \
                ({0}x{1}).' .format(self.width, self.height))
        # convert 24-bit RGB-8:8:8 to gBRG-3:5:5:3; then per-pixel byteswap to 16-bit RGB-5:6:5
        arr = array.array("H", Image.convert("BGR;16").tobytes())
        arr.byteswap()
        pix = arr.tobytes()
        self.SetWindows ( 0, 0, self.width, self.height)
        GPIO.output(self._dc,GPIO.HIGH)
        self._spi.writebytes2(pix)	
        
    def clear(self):
        """Clear contents of image buffer"""
        _buffer = [0xff]*(self.width * self.height * 2)
        self.SetWindows ( 0, 0, self.width, self.height)
        GPIO.output(self._dc,GPIO.HIGH)
        self._spi.writebytes2(_buffer)

    def blit_rgb565(self, x1: int, y1: int, x2: int, y2: int, data: bytes):
        # SetWindows uses exclusive end coords (subtracts 1 internally)
        self.SetWindows(x1, y1, x2 + 1, y2 + 1)
        GPIO.output(self._dc, GPIO.HIGH)
        self._spi.writebytes2(data)

    def cleanup(self):
        """Release the SPI device and the DC/RST/BL GPIO lines.

        Used by the boot decoy before the native LVGL runtime claims the same SPI bus and
        GPIO lines (BCM 25, 27, 24). Safe to call more than once. The backlight line is left
        as it is (on) until LVGL takes it over.
        """
        try:
            if getattr(self, "_spi", None) is not None:
                self._spi.close()
        except Exception:
            pass
        self._spi = None
        try:
            GPIO.cleanup([self._dc, self._rst, self._bl])
        except Exception:
            pass

    def invert(self, enabled: bool = True):
        """Invert how the display interprets colors"""
        self.command(0x21 if enabled else 0x20)
