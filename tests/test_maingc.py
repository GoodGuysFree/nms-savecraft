"""The garbage collector runs on the window's thread only (gui/maingc.py): a Tk object freed
by a collection on a worker thread stops the whole process."""

import gc
import threading

import pytest

from nms_savecraft.gui import maingc


def tk_root():
    tk = pytest.importorskip("tkinter")
    for _ in range(3):
        try:
            root = tk.Tk()
            root.withdraw()
            return root
        except tk.TclError as exc:
            last = exc
    pytest.skip(f"no Tk: {last}")


@pytest.fixture
def limits():
    kept, was = gc.get_threshold(), gc.isenabled()
    yield
    gc.set_threshold(*kept)
    if was:
        gc.enable()


def test_nothing_is_due_below_the_youngest_limit(limits):
    gc.collect()
    gc.set_threshold(10_000_000)
    assert maingc.due_generation() is None
    assert maingc.collect_due() is None


def test_the_youngest_is_due_past_its_limit(limits):
    gc.collect()
    gc.disable()                            # else it collects them itself first
    gc.set_threshold(1, 1_000_000, 1_000_000)
    keep = [[] for _ in range(50)]
    assert maingc.due_generation() == 0
    assert maingc.collect_due() == 0
    del keep


def test_a_collector_turned_off_collects_nothing_by_limit(limits):
    gc.set_threshold(0)
    assert maingc.due_generation() is None


def test_a_window_turns_the_collector_off_and_back_on_when_destroyed(limits):
    gc.enable()
    root = tk_root()
    maingc.start(root)
    assert not gc.isenabled()
    root.update()
    root.destroy()
    assert gc.isenabled()


def test_a_worker_thread_never_collects_while_a_window_is_open(limits):
    root = tk_root()
    maingc.start(root)
    collected_on = []

    def seen(phase, info):
        if phase == "start":
            collected_on.append(threading.current_thread())
    gc.callbacks.append(seen)
    try:
        gc.set_threshold(1, 1, 1)

        def churn():
            for _ in range(20_000):
                a = []
                a.append(a)                 # a cycle: garbage only a collection frees
        worker = threading.Thread(target=churn)
        worker.start()
        worker.join()
        assert worker not in collected_on
        root.after(maingc.TICK_MS + 50, root.quit)
        root.mainloop()                     # the window's tick collects what is due
        assert threading.main_thread() in collected_on
    finally:
        gc.callbacks.remove(seen)
        root.destroy()
