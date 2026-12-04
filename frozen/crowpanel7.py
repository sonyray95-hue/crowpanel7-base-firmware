import time
import lvgl as lv
import lcd_bus
import rgb_display
import task_handler
from machine import Pin, I2C, mem32

# Display-Aufloesung CrowPanel 7.0"
WIDTH = 800
HEIGHT = 480

# I2C-Adressen (V3.0)
GT911_ADDR = 0x5D
IO_EXP_ADDR = 0x18


def _release_i2c_pins():
    """Trennt GPIO 19/20 dauerhaft vom internen ESP32-S3 USB-PHY."""
    mem32[0x60039000] &= ~(1 << 18)  # USB_WRAP_USB_PAD_ENABLE aus
    mem32[0x60038018] &= ~0x7E00     # USB_SERIAL_JTAG Pads & Pullups aus


class Backlight:
    """Steuert die Hintergrundbeleuchtung (GPIO 2 + V3.0 I2C-Expander 0x18)."""

    def __init__(self, i2c=None, pin_num=2):
        self._i2c = i2c
        self._pin = Pin(pin_num, Pin.OUT)
        self._has_i2c_bl = False
        if self._i2c is not None:
            try:
                if IO_EXP_ADDR in self._i2c.scan():
                    self._has_i2c_bl = True
            except OSError:
                pass

    def on(self, brightness=245):
        self._pin.value(1)
        if self._has_i2c_bl:
            try:
                self._i2c.writeto(IO_EXP_ADDR, bytes([brightness]))
            except OSError:
                pass

    def off(self):
        self._pin.value(0)
        if self._has_i2c_bl:
            try:
                self._i2c.writeto(IO_EXP_ADDR, bytes([0x00]))
            except OSError:
                pass


def _init_touch(i2c):
    """Initialisiert den GT911 als LVGL-9-Pointer-Input-Device."""
    devs = i2c.scan()
    print("crowpanel7 I2C:", [hex(d) for d in devs])

    if GT911_ADDR not in devs:
        print("crowpanel7: GT911 (0x5d) nicht gefunden – Touch deaktiviert")
        return None

    last_x = 0
    last_y = 0

    def _read_cb(indev, data):
        nonlocal last_x, last_y
        try:
            status = i2c.readfrom_mem(GT911_ADDR, 0x814E, 1, addrsize=16)[0]
            touches = status & 0x0F
            if (status & 0x80) and touches > 0:
                buf = i2c.readfrom_mem(GT911_ADDR, 0x8150, 4, addrsize=16)
                last_x = buf[0] | (buf[1] << 8)
                last_y = buf[2] | (buf[3] << 8)
                data.point.x = last_x
                data.point.y = last_y
                data.state = lv.INDEV_STATE.PRESSED
            else:
                data.point.x = last_x
                data.point.y = last_y
                data.state = lv.INDEV_STATE.RELEASED

            if status & 0x80:
                i2c.writeto_mem(GT911_ADDR, 0x814E, b"\x00", addrsize=16)
        except OSError:
            data.point.x = last_x
            data.point.y = last_y
            data.state = lv.INDEV_STATE.RELEASED

    indev = lv.indev_create()
    indev.set_type(lv.INDEV_TYPE.POINTER)
    indev.set_read_cb(_read_cb)
    print("crowpanel7: GT911 Touch aktiv (0x5d)")
    return indev


def init(start_task_handler=True):
    """Initialisiert Display, Backlight und GT911-Touch. Gibt (disp, bl, touch) zurueck."""
    if not lv.is_initialized():
        lv.init()

    # 1. I2C-Pins freigeben & Bus mit stabilen 100 kHz starten
    _release_i2c_pins()
    i2c = I2C(0, scl=Pin(20), sda=Pin(19), freq=100000, timeout=50000)

    # 2. RGB-Display-Bus (CrowPanel 7.0" ESP32-S3 Pinout)
    display_bus = lcd_bus.RGBBus(
        hsync=39,
        vsync=40,
        de=41,
        pclk=0,
        data0=15, data1=7,  data2=6,  data3=5,  data4=4,             # B0..B4
        data5=9,  data6=46, data7=3,  data8=8,  data9=16, data10=1,  # G0..G5
        data11=14, data12=21, data13=47, data14=48, data15=45,       # R0..R4
        freq=12000000,
        hsync_front_porch=40,
        hsync_back_porch=40,
        hsync_pulse_width=48,
        vsync_front_porch=13,
        vsync_back_porch=31,
        vsync_pulse_width=1,
        pclk_active_low=True,
    )

    disp = rgb_display.RGBDisplay(
        data_bus=display_bus,
        display_width=WIDTH,
        display_height=HEIGHT,
        color_space=lv.COLOR_FORMAT.RGB565,
        rgb565_byte_swap=False,
    )
    disp.set_power(True)

    # 3. Backlight einschalten
    bl = Backlight(i2c=i2c, pin_num=2)
    bl.on()

    # 4. GT911-Touch einbinden
    touch = _init_touch(i2c)

    # 5. LVGL Task-Handler starten
    if start_task_handler:
        task_handler.TaskHandler(duration=10)

    return disp, bl, touch
