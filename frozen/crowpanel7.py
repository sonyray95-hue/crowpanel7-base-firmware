import lcd_bus
import rgb_display
import lvgl as lv
from machine import Pin, PWM, I2C

WIDTH = 800
HEIGHT = 480

_DATA_PINS = (
    15, 7, 6, 5, 4,
    9, 46, 3, 8, 16, 1,
    14, 21, 47, 48, 45,
)

_REFS = []


class Backlight:
    def __init__(self, pin_num=2, freq=1200):
        self._pwm = PWM(Pin(pin_num), freq=freq)
        self.set_percent(100)

    def set_percent(self, pct):
        pct = max(0, min(100, int(pct)))
        self._pwm.duty_u16(int((pct / 100.0) * 65535))


class _GT911Indev:
    def __init__(self, i2c, addr=0x5D):
        self.i2c = i2c
        self.addr = addr
        self.last_x = 0
        self.last_y = 0
        self.indev = None

    def read_cb(self, indev, data):
        try:
            st = self.i2c.readfrom_mem(self.addr, 0x814E, 1, addrsize=16)[0]
            if (st & 0x80) != 0:
                if (st & 0x0F) > 0:
                    raw = self.i2c.readfrom_mem(self.addr, 0x8150, 4, addrsize=16)
                    x = raw[0] | (raw[1] << 8)
                    y = raw[2] | (raw[3] << 8)
                    if 0 <= x < WIDTH and 0 <= y < HEIGHT:
                        self.last_x = x
                        self.last_y = y
                    data.point.x = self.last_x
                    data.point.y = self.last_y
                    data.state = lv.INDEV_STATE.PRESSED
                else:
                    data.point.x = self.last_x
                    data.point.y = self.last_y
                    data.state = lv.INDEV_STATE.RELEASED
                self.i2c.writeto_mem(self.addr, 0x814E, b"\x00", addrsize=16)
                return
        except Exception:
            pass
        data.point.x = self.last_x
        data.point.y = self.last_y
        data.state = lv.INDEV_STATE.RELEASED


def init(pclk_hz=12_000_000, backlight_pct=100):
    bl = Backlight(pin_num=2)
    bl.set_percent(backlight_pct)

    bus = lcd_bus.RGBBus(
        hsync=39,
        vsync=40,
        de=41,
        pclk=0,
        data0=_DATA_PINS[0],   data1=_DATA_PINS[1],   data2=_DATA_PINS[2],   data3=_DATA_PINS[3],
        data4=_DATA_PINS[4],   data5=_DATA_PINS[5],   data6=_DATA_PINS[6],   data7=_DATA_PINS[7],
        data8=_DATA_PINS[8],   data9=_DATA_PINS[9],   data10=_DATA_PINS[10], data11=_DATA_PINS[11],
        data12=_DATA_PINS[12], data13=_DATA_PINS[13], data14=_DATA_PINS[14], data15=_DATA_PINS[15],
        freq=pclk_hz,
        hsync_front_porch=40,
        hsync_back_porch=40,
        hsync_pulse_width=48,
        hsync_idle_low=True,
        vsync_front_porch=13,
        vsync_back_porch=31,
        vsync_pulse_width=1,
        vsync_idle_low=True,
        de_idle_high=False,
        pclk_idle_high=False,
        pclk_active_low=True,
        rgb565_dither=False,
    )

    buf1 = bus.allocate_framebuffer(WIDTH * HEIGHT * 2, lcd_bus.MEMORY_SPIRAM)
    buf2 = bus.allocate_framebuffer(WIDTH * HEIGHT * 2, lcd_bus.MEMORY_SPIRAM)

    disp = rgb_display.RGBDisplay(
        data_bus=bus,
        display_width=WIDTH,
        display_height=HEIGHT,
        frame_buffer1=buf1,
        frame_buffer2=buf2,
        color_space=lv.COLOR_FORMAT.RGB565,
        rgb565_byte_swap=False,
    )
    disp.set_power(True)

    touch_drv = None
    i2c = None
    indev = None
    try:
        i2c = I2C(0, scl=Pin(20), sda=Pin(19), freq=100000)
        devs = i2c.scan()
        addr = 0x5D if 0x5D in devs else (0x14 if 0x14 in devs else None)
        if addr is not None:
            touch_drv = _GT911Indev(i2c, addr)
            indev = lv.indev_create()
            indev.set_type(lv.INDEV_TYPE.POINTER)
            indev.set_read_cb(touch_drv.read_cb)
            touch_drv.indev = indev
    except Exception as e:
        print("GT911 Init Hinweis:", e)

    _REFS.clear()
    _REFS.extend((bl, bus, buf1, buf2, disp, i2c, touch_drv, indev))
    return disp, bl, touch_drv
