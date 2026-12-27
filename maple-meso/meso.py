"""사냥 중 획득 메소를 화면에서 읽어 누적 표시 (Windows 전용, 화면만 읽음)."""
import asyncio
import re
import sys
import time
import tkinter as tk
from collections import Counter
from pathlib import Path
from tkinter import messagebox

INTERVAL_MS = 150
FORGET_SEC = 2.0  # 이 시간 동안 안 보이면 사라진 메시지로 본다
AMOUNT = re.compile(r"\+(\d[\d,.]*)")


def amounts(lines):
    """'메소를 얻었습니다 (+2174)' 형태의 줄에서 금액만 뽑는다."""
    found = []
    for line in lines:
        text = line.replace(" ", "")
        match = AMOUNT.search(text)
        if match and "메소" in text and "경험치" not in text:
            found.append(int(re.sub(r"[,.]", "", match[1])))
    return found


def count_new(seen, cur, now):
    """새로 확인된 금액의 합을 돌려준다.

    두 번 읽힌 금액만 더해 순간적인 오독을 버리고, 이미 더한 금액은
    화면에서 사라질 때까지 다시 더하지 않는다.
    seen: 금액 -> [직전에 보인 개수, 더한 개수, 마지막으로 본 시각]
    """
    for value in [v for v, e in seen.items() if now - e[2] > FORGET_SEC]:
        del seen[value]
    gained = 0
    for value, count in Counter(cur).items():
        entry = seen.setdefault(value, [0, 0, now])
        confirmed = min(count, entry[0])
        if confirmed > entry[1]:
            gained += value * (confirmed - entry[1])
            entry[1] = confirmed
        entry[0], entry[2] = count, now
    return gained


def parse_meso(text):
    """'1,234,567' 형태의 입력을 정수로. 숫자가 아니면 None."""
    text = text.replace(",", "").replace(" ", "")
    return int(text) if text.isascii() and text.isdigit() else None


WOOD, ORANGE, CREAM, PAPER, BROWN = "#8a4b1f", "#f28c28", "#fdf0cf", "#fffaf0", "#5a3212"
FONT = "맑은 고딕"


def build_ui(root, on_apply, on_reset):
    """나무 테두리 창을 만들고, (획득, 현재 메소)를 표시하는 함수를 돌려준다."""
    root.title("메소 주머니")
    root.configure(bg=WOOD)
    root.resizable(False, False)
    frame = tk.Frame(root, bg=CREAM, highlightbackground="#ffd36b", highlightthickness=3)
    frame.pack(padx=6, pady=6)

    header = tk.Canvas(frame, width=300, height=44, bg=ORANGE, highlightthickness=0)
    header.pack(fill="x")
    header.create_oval(12, 7, 42, 37, fill="#ffd93b", outline=BROWN, width=2)  # 동전
    header.create_oval(17, 12, 37, 32, outline="#d99a00", width=2)
    header.create_text(27, 22, text="M", fill=BROWN, font=(FONT, 11, "bold"))
    for dx, dy, color in ((2, 2, BROWN), (0, 0, "white")):  # 그림자 글씨
        header.create_text(52 + dx, 22 + dy, text="메소 주머니", anchor="w",
                           fill=color, font=(FONT, 14, "bold"))

    def card(title, size):
        box = tk.Frame(frame, bg=PAPER, highlightbackground="#d9a760", highlightthickness=2)
        box.pack(fill="x", padx=10, pady=(10, 0))
        tk.Label(box, text=title, bg=PAPER, fg="#a0713c", font=(FONT, 9, "bold")).pack(anchor="w", padx=8)
        value = tk.Label(box, bg=PAPER, fg=BROWN, font=(FONT, size, "bold"))
        value.pack(anchor="e", padx=8, pady=(0, 4))
        return value

    gained_label = card("이번 사냥 획득", 20)
    current_label = card("현재 메소", 15)

    def button(parent, text, color, command):
        return tk.Button(parent, text=text, command=command, bg=color, fg="white",
                         activebackground=color, activeforeground="white", relief="raised",
                         bd=3, cursor="hand2", font=(FONT, 10, "bold"), padx=10)

    row = tk.Frame(frame, bg=CREAM)
    row.pack(fill="x", padx=10, pady=(10, 0))
    entry = tk.Entry(row, width=16, justify="right", bg="white", fg=BROWN, relief="solid",
                     bd=1, font=(FONT, 11))
    entry.pack(side="left", fill="x", expand=True, ipady=4)

    def apply(_event=None):
        value = parse_meso(entry.get())
        if value is None:
            entry.config(bg="#ffd6d6")  # 숫자가 아니면 분홍색
            return
        entry.config(bg="white")
        entry.delete(0, "end")
        on_apply(value)

    entry.bind("<Return>", apply)
    button(row, "현재 메소 입력", "#5aa83c", apply).pack(side="left", padx=(6, 0))
    button(frame, "획득량 초기화", "#d9534f", on_reset).pack(fill="x", padx=10, pady=10)

    def show(gained, current):
        gained_label.config(text=f"+{gained:,} 메소")
        current_label.config(text="아래에 입력하세요" if current is None else f"{current:,} 메소")

    show(0, None)
    return show


def select_region(root):
    """마우스 드래그로 획득 메시지 영역을 지정한다."""
    overlay = tk.Toplevel(root)
    overlay.attributes("-fullscreen", True, "-alpha", 0.3, "-topmost", True)
    canvas = tk.Canvas(overlay, cursor="cross", bg="black", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    canvas.create_text(overlay.winfo_screenwidth() // 2, 40, fill="white",
                       text="메소 획득 메시지가 뜨는 영역을 드래그하세요 (ESC: 종료)")
    start, box = [], []

    def press(e):
        start[:] = [e.x_root, e.y_root, e.x, e.y]

    def drag(e):
        canvas.delete("box")
        canvas.create_rectangle(start[2], start[3], e.x, e.y, outline="red", width=2, tags="box")

    def release(e):
        left, top = min(start[0], e.x_root), min(start[1], e.y_root)
        width, height = abs(e.x_root - start[0]), abs(e.y_root - start[1])
        if width > 10 and height > 10:
            box.append({"left": left, "top": top, "width": width, "height": height})
            overlay.destroy()

    canvas.bind("<ButtonPress-1>", press)
    canvas.bind("<B1-Motion>", drag)
    canvas.bind("<ButtonRelease-1>", release)
    overlay.bind("<Escape>", lambda e: overlay.destroy())
    overlay.focus_force()
    root.wait_window(overlay)
    return box[0] if box else None


def main():
    import ctypes

    import mss
    from PIL import Image, ImageChops
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter

    if "--selftest" in sys.argv:  # 빌드 검사: exe에 필요한 모듈이 모두 들어갔는지
        return

    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # 화면 배율에서도 좌표가 맞도록
    engine = OcrEngine.try_create_from_language(Language("ko"))
    if engine is None:
        tk.Tk().withdraw()  # exe에는 콘솔이 없으므로 창으로 안내
        messagebox.showerror("메소 주머니", "Windows 설정 > 시간 및 언어에서 한국어 OCR(언어 팩)을 설치해 주세요.")
        return

    root = tk.Tk()
    root.withdraw()
    region = select_region(root)
    if region is None:
        return

    root.deiconify()
    root.attributes("-topmost", True)

    sct = mss.mss()
    loop = asyncio.new_event_loop()
    state = {"total": 0, "base": None, "first": True, "last": None}
    seen = {}
    # 인식 결과 기록 (오차 원인 확인용), 실행할 때마다 새로 쓴다
    app = Path(sys.executable if getattr(sys, "frozen", False) else __file__)
    log = open(app.with_name("meso-log.txt"), "w", encoding="utf-8")

    def refresh():
        base = state["base"]
        show(state["total"], None if base is None else base + state["total"])

    def on_apply(value):  # 입력한 값이 지금의 현재 메소
        state["base"] = value - state["total"]
        refresh()

    def on_reset():  # 획득량만 0으로, 현재 메소는 유지
        if state["base"] is not None:
            state["base"] += state["total"]
        state["total"] = 0
        refresh()

    show = build_ui(root, on_apply, on_reset)

    async def read_lines():
        shot = sct.grab(region)
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        # 흰 글씨만 남겨 배경 효과를 지우고, 흰 바탕에 검은 글씨로 바꾼다
        red, green, blue = image.split()
        darkest = ImageChops.darker(ImageChops.darker(red, green), blue)
        image = darkest.point(lambda v: 0 if v > 170 else 255)
        image = image.resize((image.width * 3, image.height * 3))  # 작은 글씨 인식률 향상
        writer = DataWriter()
        writer.write_bytes(image.convert("RGBA").tobytes("raw", "BGRA"))
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height)
        result = await engine.recognize_async(bitmap)
        return [line.text for line in result.lines]

    def tick():
        lines = loop.run_until_complete(read_lines())
        cur = amounts(lines)
        now = time.monotonic()
        gained = count_new(seen, cur, now)
        if state["first"]:  # 시작 시점에 이미 떠 있던 메시지는 제외
            for entry in seen.values():
                entry[1] = entry[0]
            state["first"] = False
        state["total"] += gained
        refresh()
        if lines != state["last"] or gained:
            log.write(f"{time.strftime('%H:%M:%S')} +{gained} {lines}\n")
            log.flush()
            state["last"] = lines
        root.after(INTERVAL_MS, tick)

    tick()
    root.mainloop()


if __name__ == "__main__":
    main()
