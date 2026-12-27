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
        messagebox.showerror("획득 메소", "Windows 설정 > 시간 및 언어에서 한국어 OCR(언어 팩)을 설치해 주세요.")
        return

    root = tk.Tk()
    root.withdraw()
    region = select_region(root)
    if region is None:
        return

    root.deiconify()
    root.title("획득 메소")
    root.attributes("-topmost", True)
    label = tk.Label(root, text="획득 0 메소", font=("맑은 고딕", 18, "bold"), padx=20, pady=10)
    label.pack()

    sct = mss.mss()
    loop = asyncio.new_event_loop()
    state = {"total": 0, "first": True, "last": None}
    seen = {}
    # 인식 결과 기록 (오차 원인 확인용), 실행할 때마다 새로 쓴다
    app = Path(sys.executable if getattr(sys, "frozen", False) else __file__)
    log = open(app.with_name("meso-log.txt"), "w", encoding="utf-8")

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
        label.config(text=f"획득 {state['total']:,} 메소")
        if lines != state["last"] or gained:
            log.write(f"{time.strftime('%H:%M:%S')} +{gained} {lines}\n")
            log.flush()
            state["last"] = lines
        root.after(INTERVAL_MS, tick)

    tick()
    root.mainloop()


if __name__ == "__main__":
    main()
