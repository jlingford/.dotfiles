# ~/.chimera/autostyle.py
#
# Startup commands in ChimeraX run before any structure exists, so anything
# that touches atoms/cartoons does nothing at startup.  This script watches for
# models being opened and runs the "restyle" alias (defined in chimrc.cxc)
# once per open, on the next frame.
#
# Loaded from chimrc.cxc with:   runscript ~/.chimera/autostyle.py

from chimerax.core.commands import run
from chimerax.core.models import ADD_MODELS
from chimerax.core.triggerset import DEREGISTER

STYLE_COMMAND = "restyle"   # the alias in chimrc.cxc holding all model styling

_state = {"busy": False, "restoring": False, "queued": False}


def _apply(ses):
    _state["busy"] = True
    try:
        run(ses, STYLE_COMMAND, log=False)
    except Exception as e:
        ses.logger.warning("autostyle: %s failed: %s" % (STYLE_COMMAND, e))
    finally:
        _state["busy"] = False
        _state["queued"] = False


def _queue(ses):
    # Styling is deferred to the next frame so that it happens after the open
    # command has finished building the model (and so that opening 5 files in
    # one command only styles once).
    if _state["queued"]:
        return
    _state["queued"] = True

    def _cb(*args, ses=ses):
        _apply(ses)
        return DEREGISTER

    if getattr(ses.ui, "is_gui", False):
        ses.triggers.add_handler("new frame", _cb)
    else:
        _apply(ses)          # nogui: no frames are drawn, so style now


def _on_add_models(trigger_name, models, *, ses=session):
    if _state["busy"] or _state["restoring"]:
        return
    from chimerax.atomic import AtomicStructure
    if not any(isinstance(m, AtomicStructure) for m in models):
        return               # ignore surfaces, maps, volumes, etc.
    _queue(ses)


def _restore_begin(*args):
    _state["restoring"] = True       # never clobber a saved session's styling


def _restore_end(*args):
    _state["restoring"] = False


# Keep the handlers alive for the life of the session.
session._autostyle_handlers = [
    session.triggers.add_handler(ADD_MODELS, _on_add_models),
    session.triggers.add_handler("begin restore session", _restore_begin),
    session.triggers.add_handler("end restore session", _restore_end),
]

# If something is already open (e.g. chimrc opened after a structure), style it.
from chimerax.atomic import AtomicStructure
if session.models.list(type=AtomicStructure):
    _queue(session)

session.logger.info("autostyle: will run '%s' when structures are opened" % STYLE_COMMAND)
