#!/usr/bin/env python3

'''
Simple example: profile some work across threads and a subprocess, then read
the resulting profiles and print a summary.

Run with:
    RADICAL_PROFILE=True python examples/profiler_example.py
'''

import os
import time
import glob
import random
import threading
import multiprocessing

import radical.prof as rp


PROF_DIR = '/tmp/rp_example'


# ------------------------------------------------------------------------------
#
def worker(name, n_items):
    '''simulate processing a batch of items'''

    with rp.Profiler(name=name, ns='radical', path=PROF_DIR) as prof:

        prof.prof('batch_start', msg='items=%d' % n_items)

        for i in range(n_items):
            uid = '%s.item.%04d' % (name, i)

            prof.prof('item_start', uid=uid, state='NEW')
            time.sleep(random.uniform(0.001, 0.005))  # simulate work

            prof.prof('advance', uid=uid, state='RUNNING')
            time.sleep(random.uniform(0.002, 0.010))  # simulate more work

            prof.prof('advance', uid=uid, state='DONE')

        prof.prof('batch_done', msg='items=%d' % n_items)


# ------------------------------------------------------------------------------
#
def child_process(name, n_items):
    '''entry point for subprocess worker'''

    os.environ['RADICAL_PROFILE'] = 'True'
    worker(name, n_items)


# ------------------------------------------------------------------------------
#
def main():

    # clean up old profiles
    for f in glob.glob('%s/*.prof' % PROF_DIR):
        os.unlink(f)

    # --- write profiles from threads and a subprocess ---

    threads = []
    for i in range(2):
        name = 'thread_worker.%d' % i
        t = threading.Thread(target=worker, args=(name, 10))
        t.start()
        threads.append(t)

    proc = multiprocessing.Process(target=child_process,
                                   args=('proc_worker.0', 8))
    proc.start()

    for t in threads:
        t.join()
    proc.join()

    # --- read and analyze ---

    prof_files = sorted(glob.glob('%s/*.prof' % PROF_DIR))
    print('profile files found: %d' % len(prof_files))
    for f in prof_files:
        print('  %s' % f)
    print()

    profs = rp.read_profiles(prof_files, sid='example.0000')

    # combine into a single timeline
    combined, accuracy = rp.combine_profiles(profs)

    # --- print summary ---

    events     = {}  # event name -> count
    entities   = {}  # entity type -> set of uids
    t_first    = None
    t_last     = None

    for row in combined:

        t = row[rp.TIME]
        if t_first is None or t < t_first: t_first = t
        if t_last  is None or t > t_last:  t_last  = t

        ename = row[rp.EVENT]
        events[ename] = events.get(ename, 0) + 1

        etype = row[rp.ENTITY]
        uid   = row[rp.UID]
        if etype not in entities:
            entities[etype] = set()
        if uid:
            entities[etype].add(uid)

    print('combined timeline: %d events over %.4fs' %
          (len(combined), (t_last - t_first) if t_first is not None else 0))
    print()

    print('event counts:')
    for ename in sorted(events):
        print('  %-20s %5d' % (ename, events[ename]))
    print()

    print('entity types:')
    for etype in sorted(entities):
        print('  %-20s %5d unique uids' % (etype, len(entities[etype])))
    print()

    # show per-item durations for one worker
    first_prof = prof_files[0]
    rows = profs[first_prof]
    items = {}
    for row in rows:
        uid = row[rp.UID]
        if not uid or 'item' not in uid:
            continue
        if uid not in items:
            items[uid] = {'start': None, 'end': None}
        state = row[rp.STATE]
        if state == 'NEW':
            items[uid]['start'] = row[rp.TIME]
        elif state == 'DONE':
            items[uid]['end'] = row[rp.TIME]

    print('per-item durations (%s):' % os.path.basename(first_prof))
    for uid in sorted(items):
        info = items[uid]
        if info['start'] is not None and info['end'] is not None:
            dur = info['end'] - info['start']
            print('  %-40s %.4fs' % (uid, dur))

    print()
    print('done.')


# ------------------------------------------------------------------------------
#
if __name__ == '__main__':
    main()


# ------------------------------------------------------------------------------
