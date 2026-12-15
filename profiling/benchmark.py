"""Compare two revisions of the real catalog parser on identical data."""
import argparse
import cProfile
import gc
import hashlib
import importlib.util
import io
import json
import logging
import platform
import pstats
import statistics
import sys
import time
import tracemalloc
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_parser(project, alias):
    package = project / "catalog_parser"
    spec = importlib.util.spec_from_file_location(
        alias, package / "__init__.py", submodule_search_locations=[str(package)]
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {package}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[alias] = module
    spec.loader.exec_module(module)
    return importlib.import_module(f"{alias}.parser").parse_catalog


def make_catalog(count):
    cards = []
    for i in range(count):
        sku = f"AB-{i:04d}"
        name = f"Кабель USB-C {i}"
        price = f"{100 + i % 900},90 ₽"
        availability = "В наличии" if i % 3 else "Нет в наличии"
        if i % 7 == 0:
            name = f"  Кабель <b>USB</b>&nbsp;&amp; адаптер {i}  "
        if i % 11 == 0:
            price = "1&nbsp;299,90 ₽"
        if i % 37 == 0:
            price = "12,5 ₽"
        if i % 53 == 0 and i > 0:
            sku = f"AB-{i-1:04d}"
        cards.append(
            f'<article class="product"><h2>{name}</h2>'
            f'<span class="sku">{sku}</span><span class="price">{price}</span>'
            f'<span class="availability">{availability}</span></article>'
        )
    return "\n".join(cards)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def measure(function, source):
    gc.collect()
    wall_start, cpu_start = time.perf_counter(), time.process_time()
    result = function(source)
    cpu = time.process_time() - cpu_start
    wall = time.perf_counter() - wall_start
    return wall, cpu, result


def profile(function, source, target):
    gc.collect()
    profiler = cProfile.Profile()
    profiler.runcall(function, source)
    profiler.dump_stats(str(target.with_suffix('.prof')))
    output = io.StringIO()
    stats = pstats.Stats(profiler, stream=output).strip_dirs()
    stats.sort_stats('cumulative').print_stats(30)
    stats.sort_stats('tottime').print_stats(30)
    target.with_suffix('.txt').write_text(output.getvalue(), encoding='utf-8')
    hot = next(v for k, v in stats.stats.items() if k[2] == 'clean_text')
    return {'total_seconds': stats.total_tt, 'clean_text_calls': hot[1],
            'clean_text_cumulative_seconds': hot[3], 'clean_text_self_seconds': hot[2]}


def peak(function, source):
    gc.collect()
    tracemalloc.start()
    try:
        result = function(source)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--baseline', type=Path, required=True)
    ap.add_argument('--out', type=Path, default=ROOT / 'profiling' / 'local_results')
    ap.add_argument('--cards', type=int, default=10000, choices=range(1, 10001), metavar='1..10000')
    ap.add_argument('--repeat', type=int, default=9)
    args = ap.parse_args()
    if args.repeat < 3:
        ap.error('--repeat must be >= 3')
    args.out.mkdir(parents=True, exist_ok=True)
    funcs = {'before': load_parser(args.baseline.resolve(), '_before_catalog'),
             'after': load_parser(ROOT, '_after_catalog')}
    source = make_catalog(args.cards)
    logging.disable(logging.CRITICAL)  # isolate CPU work; same for both revisions
    try:
        expected = funcs['before'](source)
        assert funcs['after'](source) == expected, 'Output changed'
        expected_hash = digest(expected)
        samples = {name: {'wall': [], 'cpu': []} for name in funcs}
        # Alternate order to reduce systematic drift; warm-up done above.
        for iteration in range(args.repeat):
            order = list(funcs) if iteration % 2 == 0 else list(reversed(funcs))
            for name in order:
                wall, cpu, result = measure(funcs[name], source)
                assert result == expected, 'Output changed'
                samples[name]['wall'].append(wall)
                samples[name]['cpu'].append(cpu)
                del result
        report = {'environment': {'python': sys.version, 'platform': platform.platform(),
                                  'machine': platform.machine()},
                  'cards': args.cards, 'repeats': args.repeat,
                  'input_sha256': hashlib.sha256(source.encode()).hexdigest(),
                  'output_sha256': expected_hash, 'accepted': len(expected[0]),
                  'rejected': len(expected[1]), 'output_equal': True}
        for name, function in funcs.items():
            report[name] = {**samples[name],
                            'median_wall_seconds': statistics.median(samples[name]['wall']),
                            'median_cpu_seconds': statistics.median(samples[name]['cpu']),
                            'peak_traced_bytes': peak(function, source),
                            'profile': profile(function, source, args.out / name)}
        before, after = report['before'], report['after']
        report['speedup_wall'] = before['median_wall_seconds'] / after['median_wall_seconds']
        report['speedup_cpu'] = before['median_cpu_seconds'] / after['median_cpu_seconds']
        (args.out / 'measurements.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report, indent=2))
    finally:
        logging.disable(logging.NOTSET)


if __name__ == '__main__':
    main()
