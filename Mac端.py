#!/usr/bin/env python3
import customtkinter as ctk
import serial
import serial.tools.list_ports
import re
import threading
import queue
import math
import random
from datetime import datetime
import subprocess

# ===================== 默认配置 =====================
ALL_STUDENTS = {f"07{i:02d}" for i in range(1, 49)}
TOTAL_SEAT = 48
CLASS_BEGIN_TIME = "08:10"
SEAT_ALERT_THRESHOLD = 8
MAX_POINTS = 60
SERIAL_BAUD = 115200

data_queue = queue.Queue(maxsize=10)
ser = None
run_serial_thread = True

light_history = []
last_arrived = []
old_arrived_set = set()
enable_popup_notice = True
enable_all_voice = True  # 全部语音总开关

# 配色
COLOR_BG = "#f1f3f4"
COLOR_PANEL = "#ffffff"
COLOR_PRIMARY = "#4285f4"
COLOR_SUCCESS = "#34a853"
COLOR_WARNING = "#fbbc05"
COLOR_DANGER = "#ea4335"
COLOR_TEXT = "#202124"
COLOR_TEXT_LIGHT = "#5f6368"
COLOR_ARRIVED_BG = "#e6f4ea"
COLOR_ARRIVED_TEXT = "#137333"
COLOR_NOT_BG = "#fce8e6"
COLOR_NOT_TEXT = "#c5221f"
COLOR_LIGHT = "#1967d2"

# ===================== Mac系统语音 =====================
def system_speak(text):
    global enable_all_voice
    if not enable_all_voice:
        return
    try:
        subprocess.Popen(["say", text])
    except Exception:
        pass

# ===================== 串口解析 =====================
def parse_line(line):
    line = line.strip()
    if not line:
        return None
    list_match = re.search(r'LIST=(.+)', line)
    if list_match:
        raw = list_match.group(1)
        arrived_raw = re.findall(r'"(\d+)"', raw)
        arrived = []
        for sid in arrived_raw:
            if len(sid) == 3:
                sid = "0" + sid
            if sid in ALL_STUDENTS:
                arrived.append(sid)
        arrived_set = set(arrived)
        not_arrived = sorted(ALL_STUDENTS - arrived_set)
        return {"type": "list", "arrived": sorted(arrived), "not_arrived": not_arrived}
    data_match = re.search(r'LIGHT=(\d+),COUNT=(\d+),TIMER=(\d+:\d+)', line)
    if data_match:
        return {
            "type": "data",
            "light": int(data_match.group(1)),
            "count": int(data_match.group(2)),
            "timer": data_match.group(3),
        }
    return None

def serial_read_loop():
    global ser
    while run_serial_thread:
        if ser is None or not ser.is_open:
            threading.Event().wait(0.2)
            continue
        try:
            line = ser.readline().decode("utf-8", errors="ignore")
            res = parse_line(line)
            if res:
                data_queue.put(res)
        except Exception:
            pass
        threading.Event().wait(0.05)

# ===================== 绘图 恢复原版尺寸 =====================
def draw_pie(canvas, arrive, total):
    canvas.delete("all")
    w = canvas.winfo_width()
    h = canvas.winfo_height()
    if w < 20 or h < 20:
        return
    cx, cy = w//2, h//2
    r = min(w, h)//2 -22
    if total <= 0:
        return
    ratio = arrive / total
    canvas.create_arc(cx-r, cy-r, cx+r, cy+r, start=0, extent=360*ratio, fill=COLOR_SUCCESS, outline="#ffffff", width=4)
    canvas.create_arc(cx-r, cy-r, cx+r, cy+r, start=360*ratio, extent=360*(1-ratio), fill=COLOR_DANGER, outline="#ffffff", width=4)
    canvas.create_text(cx, cy-8, text=f"{arrive}/{total}", font=("Arial Unicode MS",16,"bold"), fill=COLOR_TEXT)
    canvas.create_text(cx, cy+16, text="已报到", font=("Arial Unicode MS",11), fill=COLOR_TEXT_LIGHT)

def draw_light_line(canvas, data, color, title, y_max):
    canvas.delete("all")
    w = canvas.winfo_width()
    h = canvas.winfo_height()
    if w < 40 or h < 40:
        return
    pad_left = 40
    pad_right = 20
    pad_top = 32
    pad_bottom = 26
    canvas.create_text(w//2,14, text=title, font=("Arial Unicode MS",13,"bold"), fill=COLOR_TEXT)
    for i in range(5):
        gy = pad_top + i*(h-pad_top-pad_bottom)//4
        canvas.create_line(pad_left, gy, w-pad_right, gy, fill="#e2e4e8", width=1, dash=(3,2))
    pts = []
    if len(data) < 2:
        for i in range(MAX_POINTS):
            x = pad_left + i*(w-pad_left-pad_right)/(MAX_POINTS-1)
            val = (math.sin(i*0.25)+1)*(y_max/2)
            y = h-pad_bottom-(val/y_max)*(h-pad_top-pad_bottom)
            pts.append((x,y))
    else:
        for i,val in enumerate(data):
            x = pad_left + i*(w-pad_left-pad_right)/(len(data)-1)
            y = h-pad_bottom-(val/y_max)*(h-pad_top-pad_bottom)
            pts.append((x,y))
    for i in range(len(pts)-1):
        x1,y1 = pts[i]
        x2,y2 = pts[i+1]
        canvas.create_line(x1,y1,x2,y2, fill=color, width=3.5)
        canvas.create_oval(x1-2.5,y1-2.5,x1+2.5,y1+2.5,fill=color,outline="")
    canvas.create_line(pad_left,pad_top,pad_left,h-pad_bottom,fill="#b8bcc4",width=1.2)
    canvas.create_line(pad_left,h-pad_bottom,w-pad_right,h-pad_bottom,fill="#b8bcc4",width=1.2)

# ===================== 功能函数 =====================
def show_new_student_popup(new_stu_list):
    global enable_popup_notice
    if not enable_popup_notice:
        return
    win = ctk.CTkToplevel(root)
    win.title("🔔新同学报到")
    win.geometry("320x160")
    win.attributes("-topmost", True)
    txt = "、".join(new_stu_list)
    ctk.CTkLabel(win, text=f"刚刚报到：\n{txt}", font=("Arial Unicode MS",14)).pack(pady=30)
    ctk.CTkButton(win, text="确定", command=win.destroy).pack()
    win.after(2200, win.destroy)
    speak_text = "，".join(new_stu_list)+"同学已报到"
    system_speak(speak_text)

def copy_to_clipboard():
    text = "\n".join(last_arrived)
    root.clipboard_clear()
    root.clipboard_append(text)

def toggle_theme():
    mode = ctk.get_appearance_mode()
    ctk.set_appearance_mode("Dark" if mode=="Light" else "Light")

def reset_all_checkin():
    global last_arrived, old_arrived_set, light_history
    last_arrived = []
    old_arrived_set = set()
    light_history.clear()
    for w in frame_arrived.winfo_children():
        w.destroy()
    for w in frame_not.winfo_children():
        w.destroy()
    var_arrived_num.set("0")
    var_occupy_seat.set("0")
    var_free_seat.set(str(TOTAL_SEAT))
    var_light.set("0")

def get_countdown_str():
    now = datetime.now()
    hh, mm = map(int, CLASS_BEGIN_TIME.split(":"))
    begin_dt = datetime(year=now.year, month=now.month, day=now.day, hour=hh, minute=mm, second=0)
    delta = begin_dt - now
    if delta.total_seconds() <= 0:
        return "✅已上课"
    sec = int(delta.total_seconds())
    h = sec // 3600
    m = (sec % 3600)//60
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:02d}"

blink_state = False
def blink_warning():
    global blink_state
    free = int(var_free_seat.get())
    try:
        th = int(setting_alert_thresh.get())
    except:
        th = SEAT_ALERT_THRESHOLD
    if free <= th:
        blink_state = not blink_state
        lab_free.configure(text_color="#ff2222" if blink_state else "#ff7777")
    else:
        lab_free.configure(text_color=COLOR_SUCCESS)
    root.after(450, blink_warning)

def random_call():
    mode = call_mode_var.get()
    pool = []
    if mode == "all":
        pool = list(ALL_STUDENTS)
    elif mode == "not_arrive":
        pool = [x for x in ALL_STUDENTS if x not in last_arrived]
    elif mode == "arrived":
        pool = last_arrived.copy()
    if len(pool)==0:
        return
    pick = random.choice(pool)
    w = ctk.CTkToplevel(root)
    w.title("🎲随机点名")
    w.geometry("300x140")
    w.attributes("-topmost",True)
    ctk.CTkLabel(w,text=f"抽到学号：{pick}",font=("Arial Unicode MS",18,"bold")).pack(pady=35)
    ctk.CTkButton(w,text="关闭",command=w.destroy).pack()
    system_speak(f"请{pick}同学回答问题")

def bell_ring():
    system_speak("上课时间到，请同学们安静准备上课")

def stat_absent():
    not_arr = sorted(set(ALL_STUDENTS)-set(last_arrived))
    cnt = len(not_arr)
    win = ctk.CTkToplevel(root)
    win.title("📋未报到统计")
    win.geometry("360x180")
    win.attributes("-topmost",True)
    ctk.CTkLabel(win,text=f"未报到总人数：{cnt}人",font=("Arial Unicode MS",15,"bold")).pack(pady=25)
    ctk.CTkButton(win,text="关闭",command=win.destroy).pack()
    system_speak(f"目前还有{cnt}位同学未报到")

class ClassTimer:
    def __init__(self):
        self.running = False
        self.left_sec =0
    def start(self,minutes):
        self.left_sec = int(minutes)*60
        self.running = True
        self.tick()
    def tick(self):
        if not self.running or self.left_sec <=0:
            if self.left_sec <=0:
                win = ctk.CTkToplevel(root)
                win.title("⏰计时结束")
                win.geometry("280x120")
                win.attributes("-topmost",True)
                ctk.CTkLabel(win,text="课堂计时时间到！",font=("Arial Unicode MS",14)).pack(pady=30)
                system_speak("计时结束")
            return
        self.left_sec -=1
        m = self.left_sec//60
        s = self.left_sec%60
        timer_var.set(f"{m:02d}:{s:02d}")
        root.after(1000,self.tick)
    def stop(self):
        self.running = False

timer_obj = ClassTimer()
def timer_start():
    try:
        m = float(timer_min_entry.get())
        timer_obj.start(m)
    except Exception:
        pass
def timer_stop():
    timer_obj.stop()

# ===================== UI更新 =====================
def update_ui():
    global last_arrived, old_arrived_set, light_history
    while not data_queue.empty():
        pkg = data_queue.get()
        if pkg["type"] == "data":
            var_light.set(str(pkg["light"]))
            light_history.append(pkg["light"])
            if len(light_history) > MAX_POINTS:
                light_history.pop(0)
        elif pkg["type"] == "list":
            new_list = pkg["arrived"]
            new_set = set(new_list)
            new_stus = list(new_set - old_arrived_set)
            if len(new_stus) > 0:
                show_new_student_popup(new_stus)
            old_arrived_set = new_set
            last_arrived = new_list
            for widget in frame_arrived.winfo_children():
                widget.destroy()
            for widget in frame_not.winfo_children():
                widget.destroy()
            for idx,sid in enumerate(pkg["arrived"]):
                r = idx//5
                c = idx%5
                item_card = ctk.CTkFrame(frame_arrived, width=72, height=40, corner_radius=12, fg_color=COLOR_ARRIVED_BG)
                item_card.grid(row=r,column=c,padx=7,pady=6)
                ctk.CTkLabel(item_card,text="✅",font=("Arial Unicode MS",16,"bold"),text_color=COLOR_ARRIVED_TEXT).pack(side="left",padx=(7,3))
                ctk.CTkLabel(item_card,text=sid,font=("Arial Unicode MS",11,"bold"),text_color=COLOR_ARRIVED_TEXT).pack(side="left")
            for idx,sid in enumerate(pkg["not_arrived"]):
                r = idx//5
                c = idx%5
                item_card = ctk.CTkFrame(frame_not, width=72, height=40, corner_radius=12, fg_color=COLOR_NOT_BG)
                item_card.grid(row=r,column=c,padx=7,pady=6)
                ctk.CTkLabel(item_card,text="❌",font=("Arial Unicode MS",16,"bold"),text_color=COLOR_NOT_TEXT).pack(side="left",padx=(7,3))
                ctk.CTkLabel(item_card,text=sid,font=("Arial Unicode MS",11,"bold"),text_color=COLOR_NOT_TEXT).pack(side="left")

    arrived_num = len(last_arrived)
    occupy_seat = arrived_num
    free_seat = TOTAL_SEAT - occupy_seat
    countdown_txt = get_countdown_str()
    rate = f"{(arrived_num / len(ALL_STUDENTS)*100):.1f}%"

    var_arrived_num.set(str(arrived_num))
    var_occupy_seat.set(str(occupy_seat))
    var_free_seat.set(str(free_seat))
    var_countdown.set(countdown_txt)
    var_rate.set(rate)

    draw_pie(canvas_pie, arrived_num, TOTAL_SEAT)
    draw_light_line(canvas_light, light_history, COLOR_LIGHT, "室内光线情况",4000)
    root.after(110, update_ui)

# ===================== 串口操作 =====================
def scan_port():
    ports = serial.tools.list_ports.comports()
    port_list = [p.device for p in ports]
    combo_port.configure(values=port_list)
    var_msg.set("端口已刷新")

def connect_port():
    global ser
    port = combo_port.get()
    if not port:
        return
    try:
        ser = serial.Serial(port, SERIAL_BAUD, timeout=0.25)
        btn_conn.configure(state="disabled", text="✅已连接")
        var_msg.set("连接成功")
    except Exception as e:
        var_msg.set(f"连接失败：{e}")

def on_closing():
    global run_serial_thread
    run_serial_thread = False
    timer_obj.stop()
    if ser and ser.is_open:
        ser.close()
    root.destroy()

# ===================== 主窗口：主看板【整个标签页做成大滚动容器，网页式上下滚动】 =====================
ctk.set_appearance_mode("Light")
ctk.set_default_color_theme("blue")

root = ctk.CTk()
root.title("高一（7）班签到增强工具箱｜本地完整版")
root.geometry("1320x760")
root.minsize(1020,640)
root.configure(bg=COLOR_BG)
root.protocol("WM_DELETE_WINDOW", on_closing)

tabview = ctk.CTkTabview(root)
tabview.pack(fill="both", expand=True, padx=10,pady=10)
tabview.add("📋主签到看板")
tabview.add("🎓课堂工具箱")
tabview.add("⚙参数设置")

# ===========标签1：主签到看板 ——【整个页面大滚动容器！网页一样上下滚动】 =========
tab_main = tabview.tab("📋主签到看板")
# 整个主看板全部内容放在scrollableframe，内容超长直接滚轮上下滑动
main_scroll_all = ctk.CTkScrollableFrame(tab_main)
main_scroll_all.pack(fill="both", expand=True)

# 工具栏放在滚动容器内部
tool_bar = ctk.CTkFrame(main_scroll_all, height=72, corner_radius=18, fg_color=COLOR_PANEL)
tool_bar.pack(fill="x", padx=8, pady=(8,12))
tool_bar.pack_propagate(False)

combo_port = ctk.CTkComboBox(tool_bar, width=190, values=[])
combo_port.place(x=12, y=12)
btn_scan = ctk.CTkButton(tool_bar, text="刷新端口", width=100, height=36, corner_radius=10, fg_color=COLOR_PRIMARY, command=scan_port)
btn_scan.place(x=210, y=12)
btn_conn = ctk.CTkButton(tool_bar, text="连接", width=90, height=36, corner_radius=10, fg_color=COLOR_SUCCESS, command=connect_port)
btn_conn.place(x=315, y=12)
var_msg = ctk.StringVar(value="等待连接")
ctk.CTkLabel(tool_bar, textvariable=var_msg, text_color=COLOR_TEXT_LIGHT, font=("Arial Unicode MS",11)).place(x=415, y=14)

btn_copy = ctk.CTkButton(tool_bar, text="📋复制报到名单", width=130, height=36, corner_radius=10, fg_color=COLOR_WARNING, command=copy_to_clipboard)
btn_copy.place(x=540, y=12)
btn_theme = ctk.CTkButton(tool_bar, text="🌓深浅切换", width=110, height=36, corner_radius=10, command=toggle_theme)
btn_theme.place(x=680, y=12)
btn_reset = ctk.CTkButton(tool_bar, text="🧹重置签到", width=110, height=36, corner_radius=10, fg_color=COLOR_DANGER, command=reset_all_checkin)
btn_reset.place(x=800, y=12)

main_container = ctk.CTkFrame(main_scroll_all, corner_radius=22, fg_color=COLOR_PANEL)
main_container.pack(fill="x", expand=False, padx=8, pady=0)
main_container.grid_columnconfigure(0, weight=1)
main_container.grid_columnconfigure(1, weight=1)

var_light = ctk.StringVar(value="0")
var_arrived_num = ctk.StringVar(value="0")
var_occupy_seat = ctk.StringVar(value="0")
var_free_seat = ctk.StringVar(value="48")
var_countdown = ctk.StringVar(value="--:--")
var_rate = ctk.StringVar(value="0.0%")

left_frame = ctk.CTkFrame(main_container, corner_radius=20, fg_color="#f8f9fa")
left_frame.grid(row=0,column=0,sticky="nsew",padx=10,pady=14)
left_frame.grid_rowconfigure(2, weight=1)

overview_card = ctk.CTkFrame(left_frame, corner_radius=18, fg_color=COLOR_PANEL)
overview_card.pack(fill="x", padx=14, pady=14)
ctk.CTkLabel(overview_card, text="📊 报到 & 座位概览", font=("Arial Unicode MS",14,"bold"), text_color=COLOR_TEXT).pack(anchor="w", padx=18, pady=(16,10))
stat_row = ctk.CTkFrame(overview_card, corner_radius=0)
stat_row.pack(fill="x", padx=18, pady=(0,16))
for i in range(6):
    stat_row.grid_columnconfigure(i, weight=1)

stats = [
    ("☀️光线值", var_light, COLOR_LIGHT),
    ("👥已报到", var_arrived_num, COLOR_DANGER),
    ("🪑占用座位", var_occupy_seat, COLOR_WARNING),
    ("✨剩余空位", var_free_seat, COLOR_SUCCESS),
    ("⏳上课倒计时", var_countdown, "#8034eb"),
    ("📈上座率", var_rate, "#00897b")
]
lab_list = []
for i,(lab,txtvar,col) in enumerate(stats):
    c = ctk.CTkFrame(stat_row, corner_radius=14, fg_color="#f1f3f4")
    c.grid(row=0,column=i,padx=7,sticky="nsew")
    ctk.CTkLabel(c, text=lab, font=("Arial Unicode MS",11), text_color=COLOR_TEXT_LIGHT).pack(pady=(12,5))
    lab = ctk.CTkLabel(c, textvariable=txtvar, font=("Arial Unicode MS",17,"bold"), text_color=col)
    lab.pack(pady=(0,12))
    lab_list.append(lab)
lab_free = lab_list[3]

# ====饼图恢复原版高度230====
pie_card = ctk.CTkFrame(left_frame, corner_radius=18, fg_color=COLOR_PANEL)
pie_card.pack(fill="x", padx=14, pady=(0,14))
ctk.CTkLabel(pie_card, text="🥧报到占比", font=("Arial Unicode MS",14,"bold"), text_color=COLOR_TEXT).pack(anchor="w", padx=18, pady=(16,8))
canvas_pie = ctk.CTkCanvas(pie_card, bg=COLOR_PANEL, highlightthickness=0, height=230)
canvas_pie.pack(fill="x", padx=14, pady=(0,12))

ctk.CTkLabel(left_frame, text="✅已报到学生", font=("Arial Unicode MS",14,"bold"), text_color=COLOR_SUCCESS).pack(anchor="w", padx=18, pady=(6,8))
frame_arrived = ctk.CTkScrollableFrame(left_frame, corner_radius=14, fg_color="#eef8f2")
frame_arrived.pack(fill="both", expand=True, padx=14, pady=(0,14))

right_frame = ctk.CTkFrame(main_container, corner_radius=20, fg_color="#f8f9fa")
right_frame.grid(row=0,column=1,sticky="nsew",padx=10,pady=14)
right_frame.grid_rowconfigure(1, weight=1)

ctk.CTkLabel(right_frame, text="❌未报到学生", font=("Arial Unicode MS",14,"bold"), text_color=COLOR_DANGER).pack(anchor="w", padx=18, pady=(6,8))
frame_not = ctk.CTkScrollableFrame(right_frame, corner_radius=14, fg_color="#fef0f0")
frame_not.pack(fill="both", expand=True, padx=14, pady=(0,14))

light_card = ctk.CTkFrame(right_frame, corner_radius=18, fg_color=COLOR_PANEL)
light_card.pack(fill="x", padx=14, pady=14)
canvas_light = ctk.CTkCanvas(light_card, bg=COLOR_PANEL, highlightthickness=0, height=220)
canvas_light.pack(fill="x", padx=14, pady=(0,16))

# ===========标签2：课堂工具箱 =========
tab_tool = tabview.tab("🎓课堂工具箱")
ctk.CTkLabel(tab_tool,text="🎲随机点名器",font=("Arial Unicode MS",14,"bold")).pack(anchor="w",padx=16,pady=10)
call_mode_var = ctk.StringVar(value="not_arrive")
fr_call = ctk.CTkFrame(tab_tool)
fr_call.pack(fill="x",padx=16,pady=4)
ctk.CTkRadioButton(fr_call,text="只点未报到学生",variable=call_mode_var,value="not_arrive").grid(row=0,column=0,padx=12,pady=8)
ctk.CTkRadioButton(fr_call,text="只点已报到学生",variable=call_mode_var,value="arrived").grid(row=0,column=1,padx=12,pady=8)
ctk.CTkRadioButton(fr_call,text="全体学生随机",variable=call_mode_var,value="all").grid(row=0,column=2,padx=12,pady=8)
ctk.CTkButton(fr_call,text="执行随机点名",command=random_call).grid(row=0,column=3,padx=12,pady=8)

fr_ext_btn = ctk.CTkFrame(tab_tool)
fr_ext_btn.pack(fill="x",padx=16,pady=6)
ctk.CTkButton(fr_ext_btn,text="🔔模拟上课铃",command=bell_ring).grid(row=0,column=0,padx=8)
ctk.CTkButton(fr_ext_btn,text="📋统计未报到",command=stat_absent).grid(row=0,column=1,padx=8)

ctk.CTkLabel(tab_tool,text="⏱课堂倒计时（输入分钟）",font=("Arial Unicode MS",14,"bold")).pack(anchor="w",padx=16,pady=(20,8))
fr_timer = ctk.CTkFrame(tab_tool)
fr_timer.pack(fill="x",padx=16,pady=4)
timer_min_entry = ctk.CTkEntry(fr_timer,placeholder_text="例如5",width=100)
timer_min_entry.grid(row=0,column=0,padx=8,pady=8)
timer_var = ctk.StringVar(value="00:00")
ctk.CTkLabel(fr_timer,textvariable=timer_var,font=("Arial Unicode MS",16,"bold")).grid(row=0,column=1,padx=15)
ctk.CTkButton(fr_timer,text="开始计时",command=timer_start).grid(row=0,column=2,padx=6)
ctk.CTkButton(fr_timer,text="停止计时",command=timer_stop).grid(row=0,column=3,padx=6)

ctk.CTkLabel(tab_tool,text="📝课堂临时记事本（内存临时）",font=("Arial Unicode MS",14,"bold")).pack(anchor="w",padx=16,pady=(20,8))
note_textbox = ctk.CTkTextbox(tab_tool,height=160)
note_textbox.pack(fill="both",expand=True,padx=16,pady=4)

# ===========标签3：参数设置 =========
tab_set = tabview.tab("⚙参数设置")
setting_alert_thresh = ctk.CTkEntry(tab_set,placeholder_text="空位告警阈值，默认8")
setting_alert_thresh.insert(0,str(SEAT_ALERT_THRESHOLD))
setting_alert_thresh.pack(padx=16,pady=10)

def apply_setting():
    global SEAT_ALERT_THRESHOLD,enable_popup_notice,enable_all_voice
    try:
        SEAT_ALERT_THRESHOLD = int(setting_alert_thresh.get())
    except Exception:
        pass
    enable_popup_notice = bool(popup_switch.get())
    enable_all_voice = bool(voice_master_switch.get())

popup_switch = ctk.CTkSwitch(tab_set,text="开启新报到弹窗提示")
popup_switch.select()
popup_switch.pack(padx=16,pady=8)

voice_master_switch = ctk.CTkSwitch(tab_set,text="🔊开启全部语音播报总开关")
voice_master_switch.select()
voice_master_switch.pack(padx=16,pady=8)

ctk.CTkButton(tab_set,text="应用设置",command=apply_setting).pack(pady=12)

# =====================启动 =====================
scan_port()
update_ui()
blink_warning()
t_serial = threading.Thread(target=serial_read_loop, daemon=True)
t_serial.start()

root.mainloop()
run_serial_thread = False