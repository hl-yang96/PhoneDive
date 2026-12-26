"""Exercise the real GUI with an in-memory disconnected bridge. No device access."""
from window import DesktopBridge, Window, fit, location, tk
from PIL import Image


def check():
    rect = fit((350,600),(1080,2400))
    assert rect == (40,0,270,600)
    assert location(rect,39,0) is None
    assert location(rect,40,0) == [0,0]
    assert location(rect,309,599) == [1000,1000]
    root = tk.Tk()
    b = DesktopBridge()
    view = Window(root,b)
    b.publish("connected",text="Android")
    view.tick()
    view.size=[576,1280]
    view.picture=Image.new("RGB",tuple(view.size))
    root.update()
    view.paint()
    view.task.set("查日历")
    view.submit()
    view.quit()
    assert [b.inbox.get_nowait()["kind"] for _ in range(3)]==["setup","text","close"]
    print("Window, frame mapping and controls OK")


if __name__=="__main__":
    check()
