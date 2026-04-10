# pylint: disable=unused-import

import os as _os

from .profiler import Profiler, timestamp, event_to_label
from .profiler import read_profiles, combine_profiles, rp_clean_profile
from .profiler import TIME, EVENT, COMP, TID, UID, STATE, MSG, ENTITY
from .profiler import PROF_KEY_MAX


# ------------------------------------------------------------------------------
#
# version is read from the VERSION file that setup.py writes into this directory
#
_mod_root = _os.path.dirname(__file__)

try:
    with open('%s/VERSION' % _mod_root, encoding='utf8') as _f:
        _lines = [l.strip() for l in _f.readlines()]
    version_short  = _lines[0] if len(_lines) > 0 else 'unknown'
    version_base   = _lines[1] if len(_lines) > 1 else version_short
    version_branch = _lines[2] if len(_lines) > 2 else 'unknown'
    version_tag    = _lines[3] if len(_lines) > 3 else 'unknown'
    version_detail = _lines[4] if len(_lines) > 4 else version_short
except Exception:
    version_short  = 'unknown'
    version_base   = 'unknown'
    version_branch = 'unknown'
    version_tag    = 'unknown'
    version_detail = 'unknown'

version     = version_short
__version__ = version_detail


# ------------------------------------------------------------------------------
