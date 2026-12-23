"""Redraw an area without destroying and recreating its widgets.

Views redraw an area by clearing it and building fresh widgets. On Windows
every new widget is a new native window that shows black until Tk paints it,
and the overlay is a layered window, so a rebuild flashes black.

clear(frame) no longer destroys anything right away. It marks the frame's
widgets as old, the view builds its new widgets beside them as before, and
settle() then compares the two sets before Tk draws anything:

  * a new widget with the same shape as an old one (same class, same layout
    manager, same children, recursively) is copied into the old one (text,
    colours, fonts, commands, bindings, layout options), and the new one is
    dropped before it was ever shown. Python references to the new widget
    (live callbacks, bars) are pointed at the old one, so they keep working;
  * old widgets with no match are destroyed, new ones with no match stay.

So a changed number only changes a label's text, and a changed list only
adds or removes the rows that differ. Native windows are created only when
the shape really changes.
"""

import difflib
import tkinter as tk

_pending = {}          # frame -> list of its old child widgets
_scheduled = [False]

# Options Tk only accepts when a widget is created.
_FIXED = {"class", "container", "colormap", "visual", "screen", "use"}


def clear(frame):
    """Mark the frame's children as old; settle() reuses or removes them."""
    old = _pending.setdefault(frame, [])
    known = set(map(str, old))
    old.extend(w for w in frame.winfo_children() if str(w) not in known)
    if not _scheduled[0]:
        _scheduled[0] = True
        try:
            frame.after_idle(settle)       # safety net if a caller forgets to settle
        except tk.TclError:
            _scheduled[0] = False


def clear_now(frame):
    for w in frame.winfo_children():
        w.destroy()


def settle():
    """Reconcile every cleared frame. Call after drawing, before Tk paints."""
    _scheduled[0] = False
    while _pending:
        frame, old = _pending.popitem()
        try:
            if frame.winfo_exists():
                _reconcile(frame, [w for w in old if w.winfo_exists()])
        except tk.TclError:
            pass


# ------------------------------------------------------------ shape

def _manager(w):
    return w.winfo_manager()


def _items(w):
    if w.winfo_class() != "Canvas":
        return ()
    return tuple((i, w.type(i)) for i in w.find_all())


def shape(w):
    """Everything that must match for one widget to stand in for another."""
    return (w.winfo_class(), _manager(w), _items(w),
            tuple(shape(c) for c in w.winfo_children()))


# ------------------------------------------------------------ reconcile

def _reconcile(frame, old):
    old_set = {str(w) for w in old}
    new = [w for w in frame.winfo_children() if str(w) not in old_set]
    a = [shape(w) for w in old]
    b = [shape(w) for w in new]
    pairs = {}
    for blk in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            pairs[blk.b + k] = old[blk.a + k]
    used = {str(w) for w in pairs.values()}
    for w in old:
        if str(w) not in used:
            w.destroy()

    # the order the view packed its new widgets in, by Python object
    packed = [s for s in frame.pack_slaves() if str(s) not in old_set]
    for i, n in enumerate(new):
        o = pairs.get(i)
        if o is None:
            continue
        _copy_tree(n, o)
        _copy_self_layout(n, o)
        links = []
        _links(n, o, links)
        frame.children.pop(n._name, None)
        n.tk.call("destroy", n._w)
        for nw, ow in reversed(links):          # children first
            # The old object's callbacks were replaced by the new ones; free them.
            for name in getattr(ow, "_tclCommands", None) or []:
                try:
                    ow.tk.deletecommand(name)
                except tk.TclError:
                    pass
            ow._tclCommands = None
            nw._w, nw._name = ow._w, ow._name
            nw.children = {c._name: c for c in nw.children.values()}
        frame.children[n._name] = n
    for prev, w in zip(packed, packed[1:]):
        w.pack_configure(after=prev)


def _links(new, old, out):
    out.append((new, old))
    for n, o in zip(new.winfo_children(), old.winfo_children()):
        _links(n, o, out)


def _copy_self_layout(src, dst):
    mgr = src.winfo_manager()
    info = (src.pack_info() if mgr == "pack" else src.grid_info() if mgr == "grid"
            else src.place_info() if mgr == "place" else None)
    if info is None:
        return
    info.pop("in", None)
    getattr(dst, mgr + "_configure")(**info)


def _copy_tree(src, dst):
    """Make dst look and behave like src; their shapes are equal."""
    _copy_options(src, dst)
    _copy_bindings(src, dst)
    if src.winfo_class() == "Canvas":
        for i in src.find_all():
            dst.coords(i, *src.coords(i))
            for opt in src.itemconfigure(i):
                val = src.itemcget(i, opt)
                if str(dst.itemcget(i, opt)) != str(val):
                    dst.itemconfigure(i, {opt: val})
    for s, d in zip(src.winfo_children(), dst.winfo_children()):
        _copy_tree(s, d)
    _copy_layout(src, dst)


def _copy_options(src, dst):
    try:
        opts = src.configure()
    except tk.TclError:
        return
    for opt, spec in opts.items():
        if opt in _FIXED or len(spec) < 5:      # skip aliases such as bg for background
            continue
        try:
            val = src.tk.call(src._w, "cget", "-" + opt)
            if str(src.tk.call(dst._w, "cget", "-" + opt)) != str(val):
                dst.tk.call(dst._w, "configure", "-" + opt, val)
        except tk.TclError:
            pass


def _copy_bindings(src, dst):
    seqs = set(src.bind()) | set(dst.bind())
    for seq in seqs:
        script = src.tk.call("bind", src._w, seq)
        if str(dst.tk.call("bind", dst._w, seq)) != str(script):
            dst.tk.call("bind", dst._w, seq, script)


def _copy_layout(src, dst):
    """Copy the child layout order and options of src's children onto dst's."""
    pairs = dict(zip(map(str, src.winfo_children()), dst.winfo_children()))
    slaves = [pairs[str(s)] for s in src.pack_slaves() if str(s) in pairs]
    for s, d in zip(src.winfo_children(), dst.winfo_children()):
        mgr = s.winfo_manager()
        if mgr == "pack":
            info = s.pack_info()
            info.pop("in", None)
            d.pack_configure(**info)
        elif mgr == "grid":
            info = s.grid_info()
            info.pop("in", None)
            d.grid_configure(**info)
        elif mgr == "place":
            info = s.place_info()
            info.pop("in", None)
            d.place_configure(**info)
    for prev, w in zip(slaves, slaves[1:]):
        w.pack_configure(after=prev)
    for opt in ("pack", "grid"):
        try:
            prop = src.tk.call(opt, "propagate", src._w)
            dst.tk.call(opt, "propagate", dst._w, prop)
        except tk.TclError:
            pass
