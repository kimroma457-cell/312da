"""사냥 중 획득 메소를 화면에서 읽어 누적 표시 (Windows 전용, 화면만 읽음)."""
import asyncio
import re
import sys
import tkinter as tk
from tkinter import messagebox

INTERVAL_MS = 300
NUMBER = re.compile(r"\d[\d,.]*")


def amounts(lines):
    """OCR 줄 목록에서 '메소' 획득 금액만 위에서 아래 순서로 뽑는다."""
    found = []
    for line in lines:
        text = line.replace(" ", "")
        numbers = NUMBER.findall(text)
        if "메소" in text and numbers:
            found.append(int(re.sub(r"[,.]", "", numbers[-1])))
    return found


def new_amounts(prev, cur):
    """이전 화면에 이미 있던 메시지를 빼고 새로 뜬 것만 돌려준다.

    메시지는 아래에 추가되고 위에서 사라지므로, 이전 목록의 끝과
    현재 목록의 처음이 겹친다. OCR 오독에 대비해 4줄당 1개 불일치 허용.
    """
    for k in range(min(len(prev), len(cur)), 0, -1):
        if sum(a != b for a, b in zip(prev[-k:], cur[:k])) <= k // 4:
            return cur[k:]
    return cur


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
    from PIL import Image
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
    state = {"prev": None, "total": 0}

    async def read_lines():
        shot = sct.grab(region)
        image = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        image = image.resize((image.width * 2, image.height * 2))  # 작은 글씨 인식률 향상
        writer = DataWriter()
        writer.write_bytes(image.convert("RGBA").tobytes("raw", "BGRA"))
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height)
        result = await engine.recognize_async(bitmap)
        return [line.text for line in result.lines]

    def tick():
        cur = amounts(loop.run_until_complete(read_lines()))
        if state["prev"] is not None:  # 시작 시점에 이미 떠 있던 메시지는 제외
            state["total"] += sum(new_amounts(state["prev"], cur))
            label.config(text=f"획득 {state['total']:,} 메소")
        state["prev"] = cur
        root.after(INTERVAL_MS, tick)

    tick()
    root.mainloop()


if __name__ == "__main__":
    main()
