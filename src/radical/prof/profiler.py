# pylint: disable=protected-access

import os
import sys
import csv
import time
import socket
import logging
import threading


log = logging.getLogger(__name__)


# ------------------------------------------------------------------------------
#
# We store profiles in CSV formatted files.
# The CSV field names are defined here:
#
TIME         = 0  # time of event (float, seconds since epoch)  mandatory
EVENT        = 1  # event ID (string)                           mandatory
COMP         = 2  # component which recorded the event          mandatory
TID          = 3  # uid of thread involved                      optional
UID          = 4  # uid of entity involved                      optional
STATE        = 5  # state of entity involved                    optional
MSG          = 6  # message describing the event                optional
ENTITY       = 7  # type of entity involved                     optional
PROF_KEY_MAX = 8  # iteration helper: `for _ in range(PROF_KEY_MAX):`

# Note that `ENTITY` is not written to the profile, but rather derived from the
# UID when reading the profiles.


# maximum field size allowed by the csv parser
CSV_FIELD_SIZE_LIMIT = sys.maxsize


# ------------------------------------------------------------------------------
#
# inlined helpers (originally from radical.utils)
#
def _ru_open(*args, **kwargs):
    '''ensure that we use UTF8 consistently throughout the stack'''
    if 'encoding' not in kwargs:
        kwargs['encoding'] = 'utf8'
    return open(*args, **kwargs)


def _name2env(name):
    '''convert a name like 'radical.pilot' to 'RADICAL_PILOT' '''
    return name.replace('.', '_').upper()


def _get_env_ns(key, ns, default=None):
    '''
    get an environment setting within a namespace.  For example,

        _get_env_ns('profile', 'radical.pilot.tmgr')

    will return the value of the first found env variable from the following
    sequence:

        RADICAL_PILOT_TMGR_PROFILE
        RADICAL_PILOT_PROFILE
        RADICAL_PROFILE

    or `default` if none is set.
    '''
    ns  = _name2env(ns)
    key = _name2env(key)

    base   = ''
    checks = list()
    for elem in ns.split('_'):
        base += elem + '_'
        checks.append(base + key)

    for check in reversed(checks):
        if check in os.environ:
            return os.environ[check]

    return default


def _get_hostname():
    '''look up the hostname (cached)'''
    global _hostname
    if not _hostname:
        _hostname = socket.getfqdn()
    return _hostname

_hostname = None


def _get_hostip():
    '''simplified host IP lookup (stdlib only)'''
    try:
        return socket.gethostbyname(_get_hostname())
    except socket.error:
        return '127.0.0.1'


_current_thread = threading.current_thread


# ------------------------------------------------------------------------------
#
# the profiler is not using threads and is generally threadsafe (all write ops
# should be atomic) - but alas Python threadlocks I/O streams, and those locks
# can still deadlock after fork:
#
#   - https://bugs.python.org/issue6721
#   - https://bugs.python.org/issue40399
#
# We thus have to close/reopen the prof file handle after fork.  This creates
# a bit of a mess as we now have to maintain a global list of profiler instances
# to clean up after fork... :-/
#
_profilers = list()


def _atfork_child():
    for prof, fname in _profilers:
        if prof._enabled:
            prof._handle = _ru_open(fname, 'a', buffering=1)


os.register_at_fork(after_in_child=_atfork_child)


# ------------------------------------------------------------------------------
#
class Profiler(object):
    '''
    This class is really just a persistent file handle with a convenience call
    (prof()) to write timestamped events.  Any profiling intelligence must be
    applied when reading and evaluating the created profiles.  The following
    fields are defined for each event:

        time : mandatory, float,  time in seconds since epoch
        event: mandatory, string, short, unique name of event to be recorded
        comp : optional,  string, name of component where the event originates
        tid  : optional,  string, current thread id (name)
        uid  : optional,  string, ID of entity involved (when available)
        state: optional,  string, state of entity involved, if applicable
        msg  : optional,  string, free for message describing the event

    Strings MUST NOT contain commas.  Otherwise they are encouraged to be formed
    as `[a-z][0-9a-z_.]*`.  `msg` fields are free-form, but the comma
    inhibition holds.

    Atomicity: the profile file is opened in append mode with line buffering
    (buffering=1).  Each prof() call produces one '\\n'-terminated line which
    results in exactly one write() syscall.  O_APPEND guarantees atomic
    seek-to-end + write, so multiple processes profiling to the same file will
    never produce torn or interleaved lines.

    Timestamps are system wall-clock time (time.time()).  For correct cross-host
    alignment, system clocks must be NTP-synced (e.g. via chrony or ntpd).

    The profile is enabled by setting environment variables.  For a profiler
    named `radical.utils`, the following env variables will be evaluated:

        RADICAL_UTILS_PROFILE
        RADICAL_PROFILE

    If either is present in the environment, the profile is enabled (the value
    of the setting is ignored).
    '''

    fields  = ['time', 'event', 'comp', 'thread', 'uid', 'state', 'msg']

    # --------------------------------------------------------------------------
    #
    def __init__(self, name, ns=None, path=None):
        '''
        Create a new profiler.

        The profiler is only active if the corresponding environment variable
        is set (see class docstring for the lookup order).  If inactive, all
        methods become no-ops.

        Arguments:
            name: component name, used as filename stem and default `comp` field
            ns:   namespace for env var lookup (defaults to `name`)
            path: directory for the profile file (defaults to cwd)
        '''

        if not ns:
            ns = name

        # check if this profile is enabled via an env variable
        enabled = _get_env_ns('profile', ns)

        if enabled is None:
            enabled = 'False'

        if enabled.lower() in ['0', 'false', 'off', '']:
            self._enabled = False
            return

        # profiler is enabled - set properties, open handle
        self._enabled = True
        self._handle  = None
        self._path    = path

        if not self._path:
            self._path = os.getcwd()

        self._name = name

        os.makedirs(self._path, exist_ok=True)


    # --------------------------------------------------------------------------
    #
    def _open(self):

        # we use line buffering (buffering=1) so that each '\n'-terminated
        # write results in exactly one write() syscall.  Combined with append
        # mode (O_APPEND), this guarantees atomic, non-interleaved lines even
        # when multiple processes write to the same profile file.
        fname = '%s/%s.prof' % (self._path, self._name)
        self._handle = _ru_open(fname, 'a', buffering=1)

        # register for cleanup after fork
        _profilers.append((self, fname))

        # write header and time normalization info
        t = time.time()
        self._handle.write('#%s\n' % ','.join(Profiler.fields))
        self._handle.write('%.7f,%s,%s,%s,%s,%s,%s:%s\n' %
                       (t, 'sync_abs', self._name,
                        _current_thread().name, '', '',
                        _get_hostname(), _get_hostip()))


    # --------------------------------------------------------------------------
    #
    @property
    def enabled(self):

        return self._enabled


    @property
    def path(self):

        return self._path


    # --------------------------------------------------------------------------
    #
    def enable(self):  self._enabled = True
    def disable(self): self._enabled = False


    # --------------------------------------------------------------------------
    #
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False


    # --------------------------------------------------------------------------
    #
    def close(self):
        '''Write a final END event, flush, close the file, and disable.'''

        if not self._enabled:
            return

        try:
            self.prof('END')
            self.flush()
            self._handle.close()

        except Exception:
            log.warning('error closing profiler %s', self._name, exc_info=True)

        # remove from fork-cleanup list
        _profilers[:] = [(p, f) for p, f in _profilers if p is not self]

        self._handle  = None
        self._enabled = False


    # --------------------------------------------------------------------------
    #
    def flush(self):

        if not self._enabled or not self._handle:
            return

        self._handle.flush()
        os.fsync(self._handle.fileno())


    # --------------------------------------------------------------------------
    #
    def prof(self, event, uid=None, state=None, msg=None, ts=None, comp=None,
                   tid=None):
        '''
        Record one profiling event.

        Arguments:
            event: event name (mandatory)
            uid:   entity id, or list of ids (same event written for each)
            state: entity state
            msg:   free-form message (must not contain commas)
            ts:    timestamp override (defaults to time.time())
            comp:  component override (defaults to profiler name)
            tid:   thread id override (defaults to current thread name)
        '''

        if not self._enabled:
            return

        if not self._handle:
            self._open()

        if ts   is None: ts   = time.time()
        if comp is None: comp = self._name
        if tid  is None: tid  = _current_thread().name
        if state is None: state = ''
        if msg   is None: msg   = ''

        handle = self._handle

        if uid is None or isinstance(uid, str):
            handle.write('%.7f,%s,%s,%s,%s,%s,%s\n'
                         % (ts, event, comp, tid, uid or '', state, msg))
        else:
            for _uid in uid:
                handle.write('%.7f,%s,%s,%s,%s,%s,%s\n'
                             % (ts, event, comp, tid, _uid, state, msg))


    # --------------------------------------------------------------------------
    #
    def timestamp(self):

        return time.time()


    # --------------------------------------------------------------------------
    #
    @classmethod
    def read_profiles(cls, profiles, sid=None, efilter=None):
        '''
        Read profile CSV files and return parsed rows.

        Each row is a list indexed by the module constants (TIME, EVENT, ...).
        An ENTITY field is derived from the UID prefix.  Events without a UID
        are assigned the given `sid`.

        Arguments:
            profiles: list of file paths to read
            sid:      session id, assigned to events without a uid
            efilter:  optional dict ``{field_index: [patterns...]}`` --
                      rows matching any pattern (substring) are skipped
        '''

        # set the maximum field size allowed by the csv parser
        csv.field_size_limit(CSV_FIELD_SIZE_LIMIT)

        if not efilter:
            efilter = dict()

        ret  = dict()
        last = list()

        for prof in profiles:

            with _ru_open(prof, 'r') as csvfile:

                ret[prof] = list()
                reader    = csv.reader(csvfile)

                for row in reader:

                    # skip header
                    if row[TIME].startswith('#'):
                        continue

                    # make room in the row for entity type etc.
                    row.extend([None] * (PROF_KEY_MAX - len(row)))

                    row[TIME] = float(row[TIME])

                    # we derive entity type from the uid -- but funnel
                    # some cases into 'session' as a catch-all type
                    uid = row[UID]
                    if uid:
                        row[ENTITY] = uid.split('.', 1)[0]
                    else:
                        row[ENTITY] = 'session'
                        row[UID]    = sid

                    # we should have no unset (ie. None) fields left -
                    # otherwise the profile was likely not correctly closed.
                    if None in row:
                        log.warning('row invalid [%s]: %s', prof, row)
                        continue

                    # apply the filter.  We do that after adding the entity
                    # field above, as the filter might also apply to that.
                    skip = False
                    for field, pats in efilter.items():
                        for pattern in pats:
                            if row[field] in pattern:
                                skip = True
                                break
                        if skip:
                            break

                    # fix rp issue 1117
                    if row[TIME] == 1.0 and last:
                        row[TIME] = last[TIME]

                    if not skip:
                        ret[prof].append(row)

                    last = row

        return ret


    # --------------------------------------------------------------------------
    #
    @classmethod
    def combine_profiles(cls, profs):
        '''
        We merge all profiles and sort by time.

        Each profile is expected to have a `sync_abs` timestamp written at
        profile creation.  All timestamps are normalized relative to the
        earliest observed `sync_abs` time.

        The method returns the combined profile and accuracy (always 0 since
        clock correction relies on system NTP), as a tuple.
        '''

        p_glob   = list()  # global profile
        t_min    = None    # absolute starting point of profiled session
        accuracy = 0       # for API compat (no NTP correction applied)

        if len(profs) == 1:
            return list(profs.values())[0], accuracy

        # find t_min across all sync_abs events
        for prof in profs.values():
            for entry in prof or []:
                if entry[EVENT] == 'sync_abs':
                    t = entry[TIME]
                    if t_min is None or t < t_min:
                        t_min = t

        if t_min is None:
            t_min = 0.0

        # normalize all timestamps relative to t_min
        for prof in profs.values():

            if not prof:
                continue

            for row in prof:
                row[TIME] -= t_min

            p_glob += prof

        # sort by time and return
        p_glob.sort(key=lambda k: k[TIME])

        return p_glob, accuracy


    # --------------------------------------------------------------------------
    #
    @classmethod
    def rp_clean_profile(cls, profile, sid, state_final=None, state_canceled=None):
        '''
        This method will prepare a profile for consumption in
        radical.analytics.  It performs the following actions:

          - makes sure all events have a `ename` entry
          - remove all state transitions to `CANCELLED` if a different final
            state is encountered for the same uid
          - assignes the session uid to all events without uid
          - makes sure that state transitions have an `ename` set to `state`
        '''

        entities = dict()  # things which have a uid

        if not state_final:
            state_final = []
        elif not isinstance(state_final, list):
            state_final = [state_final]

        for event in profile:

            uid   = event[UID  ]
            state = event[STATE]
            name  = event[EVENT]

            # we derive entity_type from the uid -- but funnel
            # some cases into the session
            if uid:
                event[ENTITY] = uid.split('.', 1)[0]
            else:
                event[ENTITY] = 'session'
                event[UID]    = sid
                uid = sid

            if uid not in entities:
                entities[uid] = {'states': {}, 'events': []}

            if name == 'advance':

                # this is a state progression
                assert state, 'cannot advance w/o state'
                assert uid,   'cannot advance w/o uid'

                # this is a state transition event
                event[EVENT] = 'state'

                if state in state_final and state != state_canceled:

                    # a final state other than CANCELED will cancel any previous
                    # CANCELED state.
                    if  state_canceled and \
                        state_canceled in entities[uid]['states']:
                        del entities[uid]['states'][state_canceled]

                if state in entities[uid]['states']:
                    # ignore duplicated recordings of state transitions
                    continue

                entities[uid]['states'][state] = event

            entities[uid]['events'].append(event)


        # we have evaluated, cleaned and sorted all events -- now we recreate
        # a clean profile out of them
        ret = list()
        for entity in entities.values():
            ret += entity['events']

        # sort by time and return
        ret.sort(key=lambda k: k[TIME])

        return ret


    # --------------------------------------------------------------------------
    #
    @classmethod
    def event_to_label(cls, event):

        return event[STATE] if event[EVENT] == 'state' else event[EVENT]


# --------------------------------------------------------------------------
#
def timestamp():

    return time.time()


# --------------------------------------------------------------------------
#
# keep module-level aliases for backward compatibility
#
def read_profiles(profiles, sid=None, efilter=None):
    return Profiler.read_profiles(profiles, sid=sid, efilter=efilter)

def combine_profiles(profs):
    return Profiler.combine_profiles(profs)

def rp_clean_profile(profile, sid, state_final=None, state_canceled=None):
    return Profiler.rp_clean_profile(profile, sid,
                                  state_final=state_final,
                                  state_canceled=state_canceled)

def event_to_label(event):
    return Profiler.event_to_label(event)


# ------------------------------------------------------------------------------
