# ~/.chimera/autostyle.py
#
# Startup commands in ChimeraX run before any structure exists, so anything
# that touches atoms/cartoons does nothing at startup.  This script watches for
# models being opened and runs the "restyle" alias (defined in chimrc.cxc) on
# ONLY the newly opened structures, once per open, on the next frame.
# Structures that were already open are left untouched.
#
# Loaded from chimrc.cxc with:   runscript ~/.chimera/autostyle.py

from chimerax.core.commands import run, concise_model_spec
from chimerax.core.models import ADD_MODELS
from chimerax.core.triggerset import DEREGISTER

STYLE_COMMAND = "restyle"   # alias in chimrc.cxc; called as "restyle <spec>"

_state = {"busy": False, "restoring": False, "queued": False, "pending": []}


def _apply(ses):
    models = [m for m in _state["pending"] if not m.deleted]
    _state["pending"] = []
    _state["queued"] = False
    if not models:
        return
    spec = concise_model_spec(ses, models)
    _state["busy"] = True
    try:
        run(ses, "%s %s" % (STYLE_COMMAND, spec), log=False)
    except Exception as e:
        ses.logger.warning("autostyle: %s %s failed: %s" % (STYLE_COMMAND, spec, e))
    finally:
        _state["busy"] = False


def _queue(ses, models):
    # Styling is deferred to the next frame so that it happens after the open
    # command has finished building the model (and so that opening 5 files in
    # one command only styles once).
    _state["pending"].extend(models)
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
    new = [m for m in models if isinstance(m, AtomicStructure)]
    if new:                  # ignore surfaces, maps, volumes, etc.
        _queue(ses, new)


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
_existing = session.models.list(type=AtomicStructure)
if _existing:
    _queue(session, _existing)

session.logger.info("autostyle: will run '%s <new models>' when structures are opened" % STYLE_COMMAND)
