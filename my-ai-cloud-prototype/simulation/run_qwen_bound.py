"""Second workload: writing is slower than GPU work; same production modules."""
import argparse
import json
from pathlib import Path
from run_scaling import run_case, TOPOLOGIES, Coordinator


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    if getattr(Coordinator, 'QUEUE_VERSION', 0):
        p.error('This historical harness targets the pre-queue revision. Use run_queue.py with the native queue, or check out commit add21bfee3a3aef329afd09c10c3108a9964fe90 for this baseline.')
    args.output.mkdir(parents=True, exist_ok=False)
    args.workflows, args.plan, args.write, args.gpu, args.rtt = 8, .06, .9, .3, .03
    records = []
    for index in (3, 4, 5, 6):
        for repeat in range(2):
            result = run_case(args.output / f'qwen-bound-{index}-{repeat}', *TOPOLOGIES[index], 'controlled', args, repeat)
            records.append(result)
            print(json.dumps({k: result[k] for k in ('scenario', 'repeat', 'nodes', 'completed', 'batchSeconds')}), flush=True)
    result = {'syntheticOnly': True, 'simulationInputs': {'planSeconds': args.plan, 'writeSeconds': args.write,
        'gpuSeconds': args.gpu, 'adapterRoundtripSeconds': args.rtt, 'workflowsPerBatch': 8}, 'runs': records}
    (args.output / 'results.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print('QWEN-BOUND SIMULATION COMPLETE', flush=True)


if __name__ == '__main__': main()
