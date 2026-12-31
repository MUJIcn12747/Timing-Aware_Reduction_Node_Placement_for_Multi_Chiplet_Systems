"""Split-K traffic model. All packet counts here are expectations, not measurements."""
from collections import Counter

CHIPLETS = ((0, 1, 4, 5), (2, 3, 6, 7), (8, 9, 12, 13), (10, 11, 14, 15))
TICKS_PER_CYCLE = 1000  # 1 ps tick, 1 GHz system and Ruby
CYCLE_LIMIT = 256
FLITS = 5  # 64 bytes of payload + 8-byte header on 16-byte links


def chip(r):
    return (r // 8) * 2 + (r % 4) // 2


def route(src, dst):
    path = [src]
    while src % 4 != dst % 4:
        src += 1 if src % 4 < dst % 4 else -1
        path.append(src)
    while src != dst:
        src += 4 if src < dst else -4
        path.append(src)
    return path


def workload(placement):
    if len(placement) != 4 or any(i not in '0123' for i in placement):
        raise ValueError('Use four chiplet IDs, such as 0000 or 0123.')
    flows = {}
    for block, owner in enumerate(placement):
        dst = CHIPLETS[int(owner)][block]
        for group in CHIPLETS:
            src = group[block]
            if src != dst:
                flows[src] = dst
    return flows


def expected_load(flows):
    counts = Counter()
    for src, dst in flows.items():
        path = route(src, dst)
        for edge in zip(path, path[1:]):
            counts[edge] += FLITS
    return counts


def scheduled_flows(placement, spec):
    """Expand a spec without serializing requests or predicting network delay.

    foreground_blocks optionally overrides start/count/period for each output
    block. Old specifications retain their original global foreground settings.
    """
    workload(placement)  # Validate the placement before indexing chiplets.
    blocks = spec.get('foreground_blocks', [{} for _ in range(4)])
    if len(blocks) != 4 or any(not isinstance(x, dict) for x in blocks):
        raise ValueError('foreground_blocks must contain four objects')
    rows = []
    for block, owner in enumerate(placement):
        settings = blocks[block]
        start = int(settings.get('start', spec.get('foreground_start', 0)))
        count = int(settings.get('count', spec.get('foreground_packets', 1)))
        period = int(settings.get('period', spec.get('foreground_period', 1)))
        if start < 0 or count < 1 or period < 1:
            raise ValueError('Foreground start must be nonnegative and count/period positive')
        dst = CHIPLETS[int(owner)][block]
        starts = settings.get('start_by_chiplet', [start] * 4)
        if len(starts) != 4 or any(int(x) < 0 for x in starts):
            raise ValueError('start_by_chiplet must contain four nonnegative cycles')
        for chiplet_id, group in enumerate(CHIPLETS):
            src = group[block]
            if src != dst:
                rows.append(dict(src=src, dst=dst, start=int(starts[chiplet_id]), count=count,
                                 period=period, kind='F', block=block))
    foreground_pairs = {(x['src'], x['dst']) for x in rows}
    for flow in spec.get('background', []):
        src, dst = int(flow['src']), int(flow['dst'])
        count, start, period = int(flow['count']), int(flow['start']), int(flow.get('period', 1))
        if not (0 <= src < 16 and 0 <= dst < 16 and src != dst and
                count > 0 and start >= 0 and period > 0):
            raise ValueError('Invalid background flow')
        if (src, dst) in foreground_pairs:
            raise ValueError('Background duplicates a foreground pair, making trace labels ambiguous')
        rows.append(dict(src=src, dst=dst, start=start, count=count,
                         period=period, kind='B', block=None))
    return rows


def source_schedules(placement, spec):
    schedules = [[] for _ in range(16)]
    for flow in scheduled_flows(placement, spec):
        for packet in range(flow['count']):
            schedules[flow['src']].append((flow['start'] + packet * flow['period'],
                                           flow['dst'], 1, flow['kind']))
    for schedule in schedules:
        schedule.sort(key=lambda row: (row[0], row[3] != 'F', row[1]))
    return schedules


def foreground_ready_times(spec):
    """Per-block partial-sum readiness on all four chiplets, including local data."""
    blocks = spec.get('foreground_blocks', [{} for _ in range(4)])
    if len(blocks) != 4:
        raise ValueError('Expected four foreground blocks')
    return [[int(cycle) for cycle in block.get('start_by_chiplet',
             [int(block.get('start', spec.get('foreground_start', 0)))] * 4)]
            for block in blocks]
