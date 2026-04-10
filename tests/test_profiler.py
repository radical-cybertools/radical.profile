#!/usr/bin/env python

__author__    = "Andre Merzky"
__copyright__ = "Copyright 2012-2013, The SAGA Project"
__license__   = "MIT"


import os
import copy
import time
import tempfile
import subprocess

import radical.prof as rp

# create a virgin env
old_env = copy.deepcopy(os.environ)
for _key in list(os.environ.keys()):
    if _key.startswith('RADICAL_'):
        del os.environ[_key]


# ------------------------------------------------------------------------------
#
def _cmd(cmd):

    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         shell=True)
    p.communicate()
    return p.returncode == 0


# ------------------------------------------------------------------------------
# helpers
# ------------------------------------------------------------------------------

def _make_profiler(name='test', ns='radical.utils', path=None):
    '''create an enabled profiler in a temp dir'''

    if path is None:
        path = tempfile.mkdtemp(prefix='rp_test_')

    os.environ['RADICAL_PROFILE'] = 'True'
    prof = rp.Profiler(name=name, ns=ns, path=path)
    return prof, '%s/%s.prof' % (path, name)


def _cleanup(fname):
    try   : os.unlink(fname)
    except: pass
    try:
        os.rmdir(os.path.dirname(fname))
    except: pass


def _read_lines(fname):
    '''return non-header, non-empty lines from a profile file'''
    with open(fname, encoding='utf8') as f:
        return [l.strip() for l in f if l.strip() and not l.startswith('#')]


# ------------------------------------------------------------------------------
# basic write tests
# ------------------------------------------------------------------------------

def test_profiler():
    '''
    create and check profile timestamps
    '''

    pname = 'rp.%d'        % os.getpid()
    fname = '/tmp/%s.prof' % pname
    now   = time.time()

    try:
        os.environ['RADICAL_PROFILE'] = 'True'
        prof = rp.Profiler(name=pname, ns='radical.utils', path='/tmp/')

        prof.prof('foo')
        prof.prof('bar', uid='baz')
        prof.prof('buz', ts=now)
        prof.flush()

        assert os.path.isfile(fname)

        def _grep(pat):
            return _cmd('grep -e "%s" %s' % (pat, fname))

        assert _grep('^[0-9\\.]*,foo,%s,MainThread,,,$'    %       pname )
        assert _grep('^[0-9\\.]*,bar,%s,MainThread,baz,,$' %       pname )
        assert _grep('^%.7f,buz,%s,MainThread,,,$'         % (now, pname))

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        try   : os.unlink(fname)
        except: pass


# ------------------------------------------------------------------------------
#
def test_enable():

    pname = 'rp.%d'        % os.getpid()
    fname = '/tmp/%s.prof' % pname

    try:
        os.environ['RADICAL_PROFILE'] = 'True'
        prof = rp.Profiler(name=pname, ns='radical.utils', path='/tmp/')

        prof.prof('foo')
        prof.disable()
        prof.prof('bar')
        prof.enable()
        prof.prof('buz')
        prof.flush()

        assert os.path.isfile(fname)

        def _grep(pat):
            return _cmd('grep -e "%s" %s' % (pat, fname))

        assert     _grep('foo')
        assert not _grep('bar')
        assert     _grep('buz')

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        try   : os.unlink(fname)
        except: pass


# ------------------------------------------------------------------------------
#
def test_env():
    '''
    Test that various env var settings enable/disable profiling correctly
    '''

    # --------------------------------------------------------------------------
    #
    def _assert_profiler(key, val, res):

        fname = None
        try:
            os.environ[key] = val

            pname = 'rp.%d'        % os.getpid()
            fname = '/tmp/%s.prof' % pname
            prof  = rp.Profiler(name=pname, ns='radical.utils.test',
                                path='/tmp/')
            prof.prof('foo')
            prof.flush()

            assert res == os.path.isfile(fname)
            assert res == _cmd('grep -e "^[0-9\\.]*,foo,%s," %s'
                              % (pname, fname))

        finally:
            try:    del os.environ[key]
            except: pass

            if fname:
                try   : os.unlink(fname)
                except: pass


    # --------------------------------------------------------------------------
    #
    for key in ['RADICAL_PROFILE',
                'RADICAL_UTILS_PROFILE',
                'RADICAL_UTILS_TEST_PROFILE']:

        for k in list(os.environ.keys()):
            if k.startswith('RADICAL'):
                del os.environ[k]

        for val, res in [
                         ['false', False],
                         ['',      False],
                         ['1',     True ],
                         ['true',  True ],
                         ['True',  True ],
                         ['TRUE',  True ],
                         ['false', False],
                         ['False', False],
                         ['FALSE', False],
                         ['0',     False]]:

            for k in list(os.environ.keys()):
                if k.startswith('RADICAL'):
                    del os.environ[k]

            os.environ[key] = val
            _assert_profiler(key, val, res)


# ------------------------------------------------------------------------------
#
def test_classmethods():
    '''
    Test that classmethods are accessible
    '''

    assert callable(rp.Profiler.read_profiles)
    assert callable(rp.Profiler.combine_profiles)
    assert callable(rp.Profiler.rp_clean_profile)
    assert callable(rp.Profiler.event_to_label)

    # also check module-level aliases
    assert callable(rp.read_profiles)
    assert callable(rp.combine_profiles)
    assert callable(rp.rp_clean_profile)
    assert callable(rp.event_to_label)

    # check constants
    assert rp.TIME   == 0
    assert rp.EVENT  == 1
    assert rp.COMP   == 2
    assert rp.TID    == 3
    assert rp.UID    == 4
    assert rp.STATE  == 5
    assert rp.MSG    == 6
    assert rp.ENTITY == 7


# ------------------------------------------------------------------------------
# context manager
# ------------------------------------------------------------------------------

def test_context_manager():
    '''profiler works as context manager and writes END on exit'''

    prof = None
    fname = None
    try:
        path = tempfile.mkdtemp(prefix='rp_test_')
        os.environ['RADICAL_PROFILE'] = 'True'
        pname = 'ctx.%d' % os.getpid()
        fname = '%s/%s.prof' % (path, pname)

        with rp.Profiler(name=pname, ns='radical', path=path) as prof:
            prof.prof('hello')

        # after exiting the context, file should contain END
        assert os.path.isfile(fname)
        lines = _read_lines(fname)
        events = [l.split(',')[1] for l in lines]
        assert 'hello' in events
        assert 'END'   in events

        # profiler should be disabled after close
        assert not prof.enabled

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        if fname:
            _cleanup(fname)


# ------------------------------------------------------------------------------
# close() cleans up _profilers list
# ------------------------------------------------------------------------------

def test_close_cleans_profilers():
    '''close() removes the profiler from the global _profilers list'''

    from radical.prof.profiler import _profilers

    fname = None
    try:
        prof, fname = _make_profiler(name='cleanup.%d' % os.getpid())
        prof.prof('x')  # triggers _open which appends to _profilers

        # profiler should be registered
        assert any(p is prof for p, _ in _profilers)

        prof.close()

        # profiler should be removed
        assert not any(p is prof for p, _ in _profilers)

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        if fname:
            _cleanup(fname)


# ------------------------------------------------------------------------------
# disabled profiler edge cases
# ------------------------------------------------------------------------------

def test_disabled_noop():
    '''a disabled profiler is a complete no-op'''

    for k in list(os.environ.keys()):
        if k.startswith('RADICAL'):
            del os.environ[k]

    prof = rp.Profiler(name='noop', ns='radical')
    assert not prof.enabled

    # none of these should raise
    prof.prof('foo')
    prof.flush()
    prof.close()


# ------------------------------------------------------------------------------
# prof() with all optional fields
# ------------------------------------------------------------------------------

def test_prof_optional_fields():
    '''prof() accepts all optional field overrides'''

    fname = None
    try:
        prof, fname = _make_profiler(name='opts.%d' % os.getpid())

        now = time.time()
        prof.prof('ev', uid='u1', state='S1', msg='hello',
                  ts=now, comp='mycomp', tid='mythread')
        prof.flush()

        lines = _read_lines(fname)
        # last line should be our event (skip sync_abs)
        last = lines[-1]
        fields = last.split(',')

        assert fields[1] == 'ev'
        assert fields[2] == 'mycomp'
        assert fields[3] == 'mythread'
        assert fields[4] == 'u1'
        assert fields[5] == 'S1'
        assert fields[6] == 'hello'
        assert fields[0] == '%.7f' % now

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        if fname:
            _cleanup(fname)


# ------------------------------------------------------------------------------
# prof() with uid as list (batch)
# ------------------------------------------------------------------------------

def test_prof_uid_list():
    '''prof() with a list of uids writes one line per uid'''

    fname = None
    try:
        prof, fname = _make_profiler(name='batch.%d' % os.getpid())

        uids = ['a.001', 'a.002', 'a.003']
        prof.prof('batch_ev', uid=uids, state='X')
        prof.flush()

        lines = _read_lines(fname)
        # sync_abs + 3 batch lines
        batch_lines = [l for l in lines if 'batch_ev' in l]
        assert len(batch_lines) == 3

        written_uids = [l.split(',')[4] for l in batch_lines]
        assert written_uids == uids

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        if fname:
            _cleanup(fname)


# ------------------------------------------------------------------------------
# profile file format
# ------------------------------------------------------------------------------

def test_file_format():
    '''profile file has correct CSV header and sync_abs line'''

    fname = None
    try:
        prof, fname = _make_profiler(name='fmt.%d' % os.getpid())
        prof.prof('x')
        prof.flush()

        with open(fname, encoding='utf8') as f:
            raw = f.readlines()

        # first line is the CSV header
        assert raw[0].startswith('#')
        assert 'time' in raw[0]
        assert 'event' in raw[0]

        # second line is sync_abs
        sync_line = raw[1].strip()
        fields = sync_line.split(',')
        assert fields[1] == 'sync_abs'
        # MSG field contains host:ip
        assert ':' in fields[6]

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        if fname:
            _cleanup(fname)


# ------------------------------------------------------------------------------
# path property
# ------------------------------------------------------------------------------

def test_path_property():
    '''path property returns the configured directory'''

    fname = None
    try:
        path = tempfile.mkdtemp(prefix='rp_test_')
        prof, fname = _make_profiler(name='pathtest', path=path)
        assert prof.path == path

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        if fname:
            _cleanup(fname)


# ------------------------------------------------------------------------------
# timestamp()
# ------------------------------------------------------------------------------

def test_timestamp():
    '''timestamp() returns current wall-clock time'''

    t1 = time.time()
    t2 = rp.timestamp()
    t3 = time.time()

    assert t1 <= t2 <= t3


# ------------------------------------------------------------------------------
# read_profiles
# ------------------------------------------------------------------------------

def test_read_profiles():
    '''read_profiles returns parsed rows with correct fields'''

    fname = None
    try:
        prof, fname = _make_profiler(name='read.%d' % os.getpid())

        prof.prof('ev1', uid='task.001', state='NEW')
        prof.prof('ev2', uid='task.001', state='DONE', msg='ok')
        prof.prof('ev3')  # no uid
        prof.close()

        result = rp.read_profiles([fname], sid='session.0000')

        assert fname in result
        rows = result[fname]

        # should have: sync_abs, ev1, ev2, ev3, END
        events = [r[rp.EVENT] for r in rows]
        assert 'sync_abs' in events
        assert 'ev1'      in events
        assert 'ev2'      in events
        assert 'ev3'      in events
        assert 'END'      in events

        # check that TIME is float
        for r in rows:
            assert isinstance(r[rp.TIME], float)

        # check entity derivation: task.001 -> entity 'task'
        ev1_row = [r for r in rows if r[rp.EVENT] == 'ev1'][0]
        assert ev1_row[rp.ENTITY] == 'task'
        assert ev1_row[rp.UID]    == 'task.001'
        assert ev1_row[rp.STATE]  == 'NEW'

        # events without uid get session entity and sid
        ev3_row = [r for r in rows if r[rp.EVENT] == 'ev3'][0]
        assert ev3_row[rp.ENTITY] == 'session'
        assert ev3_row[rp.UID]    == 'session.0000'

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        if fname:
            _cleanup(fname)


# ------------------------------------------------------------------------------
# read_profiles with filter
# ------------------------------------------------------------------------------

def test_read_profiles_filter():
    '''read_profiles skips rows that match the efilter'''

    fname = None
    try:
        prof, fname = _make_profiler(name='filt.%d' % os.getpid())

        prof.prof('keep_me')
        prof.prof('skip_me')
        prof.prof('keep_too')
        prof.close()

        result = rp.read_profiles([fname], sid='s.0000',
                                  efilter={rp.EVENT: ['skip_me']})
        rows   = result[fname]
        events = [r[rp.EVENT] for r in rows]

        assert 'keep_me'  in events
        assert 'keep_too' in events
        assert 'skip_me' not in events

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        if fname:
            _cleanup(fname)


# ------------------------------------------------------------------------------
# combine_profiles
# ------------------------------------------------------------------------------

def test_combine_profiles():
    '''combine_profiles merges and time-normalizes multiple profiles'''

    fname1 = None
    fname2 = None
    try:
        path = tempfile.mkdtemp(prefix='rp_test_')

        prof1, fname1 = _make_profiler(name='comb1.%d' % os.getpid(),
                                       path=path)
        prof1.prof('a1', uid='x.001')
        prof1.close()

        prof2, fname2 = _make_profiler(name='comb2.%d' % os.getpid(),
                                       path=path)
        prof2.prof('b1', uid='x.002')
        prof2.close()

        profs = rp.read_profiles([fname1, fname2], sid='s.0')
        combined, accuracy = rp.combine_profiles(profs)

        # accuracy is always 0
        assert accuracy == 0

        # combined should contain events from both profiles
        events = [r[rp.EVENT] for r in combined]
        assert 'a1' in events
        assert 'b1' in events

        # all times should be >= 0 (normalized to earliest sync_abs)
        for r in combined:
            assert r[rp.TIME] >= 0.0

        # should be sorted by time
        times = [r[rp.TIME] for r in combined]
        assert times == sorted(times)

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        if fname1: _cleanup(fname1)
        if fname2: _cleanup(fname2)


def test_combine_profiles_single():
    '''combine_profiles with a single profile returns it unchanged'''

    fname = None
    try:
        prof, fname = _make_profiler(name='single.%d' % os.getpid())
        prof.prof('only')
        prof.close()

        profs = rp.read_profiles([fname], sid='s.0')
        combined, accuracy = rp.combine_profiles(profs)

        assert accuracy == 0
        events = [r[rp.EVENT] for r in combined]
        assert 'only' in events

    finally:
        try   : del os.environ['RADICAL_PROFILE']
        except: pass
        if fname:
            _cleanup(fname)


# ------------------------------------------------------------------------------
# rp_clean_profile
# ------------------------------------------------------------------------------

def test_rp_clean_profile():
    '''rp_clean_profile processes advance events and deduplicates states'''

    sid = 'session.0000'
    t   = time.time()

    def _row(event, uid, state='', msg=''):
        r = [None] * rp.PROF_KEY_MAX
        r[rp.TIME]  = t
        r[rp.EVENT] = event
        r[rp.COMP]  = 'test'
        r[rp.TID]   = 'MainThread'
        r[rp.UID]   = uid
        r[rp.STATE] = state
        r[rp.MSG]   = msg
        return r

    profile = [
        _row('advance', 'task.001', 'NEW'),
        _row('advance', 'task.001', 'RUNNING'),
        _row('advance', 'task.001', 'RUNNING'),  # duplicate - should be dropped
        _row('advance', 'task.001', 'DONE'),
        _row('custom',  'task.001'),
    ]

    result = rp.rp_clean_profile(profile, sid,
                                 state_final=['DONE', 'CANCELED'],
                                 state_canceled='CANCELED')

    events = [(r[rp.EVENT], r[rp.STATE]) for r in result]

    # advance -> state
    assert ('state', 'NEW')     in events
    assert ('state', 'RUNNING') in events
    assert ('state', 'DONE')    in events
    assert ('custom', '')       in events

    # the duplicate RUNNING should have been dropped
    state_events = [e for e in events if e[0] == 'state']
    running_count = sum(1 for e in state_events if e[1] == 'RUNNING')
    assert running_count == 1

    # entity type derived from uid
    for r in result:
        assert r[rp.ENTITY] == 'task'


def test_rp_clean_profile_cancel_logic():
    '''rp_clean_profile: a non-canceled final state clears CANCELED from the
    dedup dict, so a later re-recording of CANCELED would not be blocked
    by the dedup check.'''

    sid = 'session.0000'
    t   = time.time()

    def _row(event, uid, state=''):
        r = [None] * rp.PROF_KEY_MAX
        r[rp.TIME]  = t
        r[rp.EVENT] = event
        r[rp.COMP]  = 'test'
        r[rp.TID]   = 'MainThread'
        r[rp.UID]   = uid
        r[rp.STATE] = state
        r[rp.MSG]   = ''
        return r

    # CANCELED then DONE then CANCELED again:
    # - first CANCELED is recorded normally
    # - DONE clears CANCELED from the dedup dict
    # - second CANCELED is therefore NOT treated as duplicate
    profile = [
        _row('advance', 'task.001', 'NEW'),
        _row('advance', 'task.001', 'CANCELED'),
        _row('advance', 'task.001', 'DONE'),
        _row('advance', 'task.001', 'CANCELED'),  # re-recorded after clear
    ]

    result = rp.rp_clean_profile(profile, sid,
                                 state_final=['DONE', 'CANCELED'],
                                 state_canceled='CANCELED')

    states = [r[rp.STATE] for r in result if r[rp.EVENT] == 'state']
    assert 'DONE' in states
    # both CANCELED events survive (the dedup dict was cleared by DONE)
    assert states.count('CANCELED') == 2


# ------------------------------------------------------------------------------
# event_to_label
# ------------------------------------------------------------------------------

def test_event_to_label():
    '''event_to_label returns state for state events, event name otherwise'''

    state_row = [None] * rp.PROF_KEY_MAX
    state_row[rp.EVENT] = 'state'
    state_row[rp.STATE] = 'RUNNING'

    assert rp.event_to_label(state_row) == 'RUNNING'

    normal_row = [None] * rp.PROF_KEY_MAX
    normal_row[rp.EVENT] = 'custom_event'
    normal_row[rp.STATE] = ''

    assert rp.event_to_label(normal_row) == 'custom_event'


# ------------------------------------------------------------------------------
#
if __name__ == '__main__':

    test_profiler()
    test_env()
    test_enable()
    test_classmethods()
    test_context_manager()
    test_close_cleans_profilers()
    test_disabled_noop()
    test_prof_optional_fields()
    test_prof_uid_list()
    test_file_format()
    test_path_property()
    test_timestamp()
    test_read_profiles()
    test_read_profiles_filter()
    test_combine_profiles()
    test_combine_profiles_single()
    test_rp_clean_profile()
    test_rp_clean_profile_cancel_logic()
    test_event_to_label()


# ------------------------------------------------------------------------------
