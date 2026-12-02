from machine import I2C, Pin, ADC
import time
import tm1637

# ---------------------- 硬件定义 ----------------------
i2c = I2C(0, sda=Pin(21), scl=Pin(22), freq=100000)
LCD_ADDR = 0x27
KEY_ADDR = 0x65

# 光敏 P2
LIGHT_SENSOR_PIN = 2
adc = ADC(Pin(LIGHT_SENSOR_PIN))
adc.atten(ADC.ATTN_11DB)

# ===== 新增声音传感器 GPIO12，5V供电 =====
SOUND_PIN = 12
adc_sound = ADC(Pin(SOUND_PIN))
adc_sound.atten(ADC.ATTN_11DB)

# 交通灯 R=25 Y=26 G=27
RED_PIN = 25
YELLOW_PIN = 26
GREEN_PIN = 27
red = Pin(RED_PIN, Pin.OUT)
yellow = Pin(YELLOW_PIN, Pin.OUT)
green = Pin(GREEN_PIN, Pin.OUT)

# 状态指示灯 GPIO5
pin5 = Pin(5, Pin.OUT)

# TM1637 Mixly原生库
CLK_PIN = 14
DIO_PIN = 15
disp = tm1637.TM1637(clk=CLK_PIN, dio=DIO_PIN)
disp.shownum(0)

# ---------------------- 计时器变量 ----------------------
timer_run = False
timer_min = 0
timer_sec = 0
timer_last = time.ticks_ms()
MAX_TIMER_MIN = 45  # 最多45分钟，到点自动清零
serial_last = time.ticks_ms()

def show_clock(minute, second):
    num = minute * 100 + second
    disp.shownum(num)

def all_off():
    red.value(0)
    yellow.value(0)
    green.value(0)

THRESHOLD_LOW  = 1200
THRESHOLD_HIGH = 2500

# LCD1602驱动（原样保留）
class LCD1602:
    def __init__(self, i2c, addr):
        self.i2c = i2c
        self.addr = addr
        self.init()
    def write_cmd(self, cmd):
        self.send(cmd, 0)
    def send(self, val, rs):
        high = val & 0xF0 | rs | 0x08
        low = (val << 4) & 0xF0 | rs | 0x08
        self.i2c.writeto(self.addr, bytes([high | 0x04, high]))
        self.i2c.writeto(self.addr, bytes([low | 0x04, low]))
    def init(self):
        self.write_cmd(0x33)
        self.write_cmd(0x32)
        self.write_cmd(0x28)
        self.write_cmd(0x0C)
        self.write_cmd(0x06)
        self.clear()
    def clear(self):
        self.write_cmd(0x01)
        time.sleep_ms(2)
    def print(self, text, col=0, row=0):
        addr = 0x80 + (0x40 * row) + col
        self.write_cmd(addr)
        for c in text:
            self.send(ord(c), 1)

# 键盘读取函数
def get_key_raw():
    try:
        d = bytearray(2)
        i2c.readfrom_mem_into(KEY_ADDR, 0x00, d)
        b0, b1 = d[0], d[1]
        if b0 == 0x01: return '1'
        if b0 == 0x02: return '4'
        if b0 == 0x04: return '7'
        if b0 == 0x08: return '*'
        if b0 == 0x10: return '2'
        if b0 == 0x20: return '5'
        if b0 == 0x40: return '8'
        if b0 == 0x80: return '0'
        if b1 == 0x01: return '3'
        if b1 == 0x02: return '6'
        if b1 == 0x04: return '9'
        if b1 == 0x08: return '#'
        if b1 == 0x10: return 'A'
        if b1 == 0x20: return 'B'
        if b1 == 0x40: return 'C'
        if b1 == 0x80: return 'D'
        return None
    except:
        return None

# *键：短按启停
def handle_star_key():
    start_t = time.ticks_ms()
    while get_key_raw() == '*':
        time.sleep_ms(50)
    return "short"

# 消抖读取其他按键
def get_key_stable():
    key = get_key_raw()
    if key is not None:
        time.sleep_ms(20)
        if get_key_raw() == key:
            while get_key_raw() is not None:
                time.sleep_ms(10)
            time.sleep_ms(20)
            return key
    return None

# 构造LIST字符串："701","704"这种格式
def make_list_str(student_list):
    items = [f'"{x}"' for x in student_list]
    return ",".join(items)

# ---------------------- 业务配置 ----------------------
valid_set = set()
for n in range(701,751):
    valid_set.add(f"{n:04d}")

entered_list = []
input_buf = ""
password_buf = ""
pwd = "23456"

lcd = LCD1602(i2c, LCD_ADDR)
lcd.print("Ready",0,0)

blink_tick = 0
blink_state = False

# 启动串口提示
print("=== SYSTEM START ===")

# 主循环
while True:
    now = time.ticks_ms()
    # ========== 计时器更新逻辑 ==========
    if timer_run:
        if time.ticks_diff(now, timer_last) >= 1000:
            timer_last = now
            timer_sec += 1
            # 满60秒 → 进1分钟，秒清零
            if timer_sec >= 60:
                timer_sec = 0
                timer_min += 1
            # 到45分钟自动全部清零、停止计时
            if timer_min >= MAX_TIMER_MIN:
                timer_run = False
                timer_min = 0
                timer_sec = 0
            show_clock(timer_min, timer_sec)

    # ========== 光控红绿灯部分（原版正常逻辑） ==========
    light_val = adc.read()
    all_off()
    if light_val < THRESHOLD_LOW:
        red.value(1)
    elif light_val <= THRESHOLD_HIGH:
        yellow.value(1)
    else:
        green.value(1)

    # ========== 读取声音传感器 ==========
    sound_raw = adc_sound.read()
    decibel = int(sound_raw / 4)

    # ========== GPIO5 状态灯，1秒闪烁 ==========
    blink_tick += 80
    if blink_tick >= 1000:
        blink_tick = 0
        blink_state = not blink_state
        pin5.value(blink_state)

    # ========== 串口上报：每1秒打印给MixlyServer ==========
    if time.ticks_diff(now, serial_last) >= 1000:
        serial_last = now
        cnt = len(entered_list)
        # 打印基础数据（带分贝）
        print(f"LIGHT={light_val},COUNT={cnt},TIMER={timer_min:02d}:{timer_sec:02d},DECIBEL={decibel}")
        # 打印已签到名单 LIST="701","702"...
        list_str = make_list_str(entered_list)
        print(f"LIST={list_str}")

    # ========== 键盘处理（完全原样保留你的LCD逻辑！） ==========
    k_raw = get_key_raw()
    if k_raw is not None:
        if k_raw == '*':
            res = handle_star_key()
            if res == "short":
                timer_run = not timer_run
        else:
            k = get_key_stable()
            if k is None:
                time.sleep_ms(80)
                continue
            if k == 'A':
                if len(input_buf) > 0:
                    input_buf = input_buf[:-1]
                lcd.clear()
                lcd.print("ID:" + input_buf,0,0)
            elif k == 'D':
                input_buf = ""
                password_buf = ""
                lcd.clear()
                lcd.print("ID:",0,0)
            elif k == '#':
                if input_buf in valid_set:
                    if input_buf not in entered_list:
                        entered_list.append(input_buf)
                        lcd.clear()
                        lcd.print("OK",0,0)
                        lcd.print(input_buf + " Sign In",0,1)
                    else:
                        lcd.clear()
                        lcd.print("Already in",0,0)
                else:
                    lcd.clear()
                    lcd.print("Invalid ID",0,0)
                time.sleep_ms(1200)
                input_buf = ""
                lcd.clear()
                lcd.print("ID:",0,0)
            elif k == 'B':
                lcd.clear()
                lcd.print(f"Count:{len(entered_list)}",0,0)
                time.sleep_ms(1200)
                lcd.clear()
                lcd.print("ID:",0,0)
            elif k == 'C':
                lcd.clear()
                lcd.print("Pwd:",0,0)
                password_buf = ""
                while True:
                    k2 = get_key_stable()
                    if k2 is not None:
                        if k2 == '#':
                            if password_buf == pwd:
                                entered_list.clear()
                                lcd.clear()
                                lcd.print("Reset OK",0,0)
                            else:
                                lcd.clear()
                                lcd.print("Pwd Err",0,0)
                            time.sleep_ms(1000)
                            password_buf = ""
                            lcd.clear()
                            lcd.print("ID:",0,0)
                            break
                        elif k2 == 'D':
                            password_buf = ""
                            lcd.clear()
                            lcd.print("ID:",0,0)
                            break
                        elif k2 == 'A':
                            if len(password_buf) > 0:
                                password_buf = password_buf[:-1]
                            lcd.clear()
                            lcd.print("Pwd:",0,0)
                            lcd.print("*"*len(password_buf),0,1)
                        else:
                            if len(password_buf) < 6:
                                password_buf += k2
                                lcd.clear()
                                lcd.print("Pwd:",0,0)
                                lcd.print("*"*len(password_buf),0,1)
                    time.sleep_ms(80)
            else:
                if len(input_buf) < 4 and k in "0123456789":
                    input_buf += k
                    lcd.clear()
                    lcd.print("ID:" + input_buf,0,0)
    time.sleep_ms(80)