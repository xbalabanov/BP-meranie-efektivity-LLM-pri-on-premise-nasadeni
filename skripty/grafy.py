#!/usr/bin/env python3
"""Vytvorí grafy FinQA z CSV výstupov analyza.py bez spúšťania modelov."""

import argparse
from collections import defaultdict
import csv
import math
from pathlib import Path
from statistics import mean, stdev


FRAMEWORKS = {'llama.cpp': 'llama.cpp', 'ollama': 'Ollama',
              'lmstudio': 'LM Studio', 'mlx-lm': 'MLX-LM'}
COLORS = ('#245785', '#a84e16', '#177362', '#73519b')
STRICT = '#245785'
NORMALIZED = '#d28d35'
TOKEN_SOURCES = {'usage', 'timings', 'ollama'}
REPEAT_NOTE = 'Priemer behov; úsečky označujú ±1 výberovú smerodajnú odchýlku medzi behmi.'


def read_csv(directory, filename, required, *, allow_empty=False):
    with (directory / filename).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if allow_empty and not reader.fieldnames:
            return []
        missing = set(required) - set(reader.fieldnames or ())
        if missing:
            raise ValueError(f'{filename}: chýbajú stĺpce {", ".join(sorted(missing))}')
        return list(reader)


def number(value):
    if value in (None, ''):
        return None
    value = float(value)
    if not math.isfinite(value) or value < 0:
        raise ValueError(f'Neplatná hodnota metriky: {value}')
    return value


def load_series(directory):
    keys = ('framework', 'platforma', 'model')
    groups = read_csv(directory, 'opakovania.csv', (*keys, 'pocet_behov'), allow_empty=True)
    if not groups:
        raise ValueError('Analýza neobsahuje žiadne skupiny dokončených behov.')
    summaries = read_csv(directory, 'suhrn.csv', (*keys, 'stav', 'beh', 'pokusy', 'planovane',
                                                  'presnost_striktna', 'presnost_normalizovana'))
    if any(row.get('dataset', 'finqa') != 'finqa' for row in summaries):
        raise ValueError('Tieto grafy majú popisy FinQA; pre BookSQL použi execution metriky zo suhrn.csv.')
    if len({g['platforma'] for g in groups}) != 1 or len({g['framework'] for g in groups}) != len(groups):
        raise ValueError('Použite jednu sériu na jednej platforme s jednou konfiguráciou na framework.')

    runs = defaultdict(list)
    for row in summaries:
        if row['stav'] == 'completed' and int(row['pokusy']) == int(row['planovane']):
            runs[tuple(row[k] for k in keys)].append(row)
    order = {name: i for i, name in enumerate(FRAMEWORKS)}
    groups.sort(key=lambda g: (order.get(g['framework'], len(order)), g['framework']))
    names = [g['framework'] for g in groups]
    by_framework = {g['framework']: sorted(runs.pop(tuple(g[k] for k in keys), []),
                                           key=lambda row: row['beh']) for g in groups}
    if runs or any(not by_framework[name] or len(by_framework[name]) != int(g['pocet_behov'])
                   for name, g in zip(names, groups)):
        raise ValueError('Dokončené behy v súhrne sa nezhodujú so skupinami v opakovania.csv.')

    selected = {name: by_framework[name][0] for name in names}
    run_ids = {row['beh']: int(row['pokusy']) for rows in by_framework.values() for row in rows}
    audit = defaultdict(list)
    for row in read_csv(directory, 'audit_odpovedi.csv',
                        ('beh', 'question_id', 'out_tokens', 'token_source', 'finish_reason', 'error')):
        if row['beh'] in run_ids:
            audit[row['beh']].append(row)
    reference = None
    for run_id, count in run_ids.items():
        ids = tuple(row['question_id'] for row in audit[run_id])
        if not ids or len(ids) != count or len(set(ids)) != count or '' in ids:
            raise ValueError(f'{run_id}: neúplné alebo duplicitné otázky v audite.')
        if reference is not None and ids != reference:
            raise ValueError('Dokončené behy nemajú rovnaké otázky v rovnakom poradí.')
        reference = ids
    return groups, by_framework, selected, audit


def aggregate_metric(groups, key):
    return [(number(g.get(key + '_priemer')), number(g.get(key + '_sd')),
             int(g.get(key + '_n') or 0)) for g in groups]


def summary_metric(runs, key, scale=1):
    output = []
    for rows in runs.values():
        values = [number(row.get(key)) for row in rows]
        values = [v * scale for v in values if v is not None]
        output.append((mean(values) if values else None, stdev(values) if len(values) > 1 else None,
                       len(values)))
    return output


def style_y(ax, labels):
    ax.set_yticks(range(len(labels)), labels)
    ax.invert_yaxis()
    ax.set_axisbelow(True)
    ax.grid(axis='x', color='#dbe2ea', linewidth=0.7)
    ax.spines[['top', 'right', 'left']].set_visible(False)
    ax.tick_params(axis='y', length=0)


def metric_figure(plt, title, labels, totals, panels, note=''):
    panels = [panel for panel in panels if any(value is not None for value, _, _ in panel[2])]
    if not panels:
        return None
    fig, axes = plt.subplots(1, len(panels), figsize=(5 * len(panels), 3.5 + 0.24 * len(labels)),
                             squeeze=False, layout='constrained')
    fig.suptitle(title, fontsize=15, fontweight='bold')
    for ax, (heading, unit, stats, decimals) in zip(axes[0], panels):
        style_y(ax, labels)
        ax.set_title(heading, loc='left', pad=10)
        ax.set_xlabel(unit)
        limit = max((value + (sd or 0) for value, sd, _ in stats if value is not None), default=0) or 1
        ax.set_xlim(0, limit * 1.37)
        for i, ((value, sd, n), total) in enumerate(zip(stats, totals)):
            if value is None:
                ax.text(limit * 0.02, i, 'bez údaja', va='center', color='#566579')
                continue
            ax.barh(i, value, height=0.53, color=COLORS[i % len(COLORS)])
            if sd is not None:
                ax.errorbar(value, i, xerr=sd, fmt='none', ecolor='#1d2935', capsize=3, linewidth=1)
            annotation = f'{value:.{decimals}f}'.replace('.', ',')
            if n != total or n == 1:
                annotation += f'  ({n}/{total})'
            ax.annotate(annotation, (value + (sd or 0), i), xytext=(5, 0), textcoords='offset points',
                        va='center', fontsize=9)
    fig.supxlabel(REPEAT_NOTE + ('\n' + note if note else ''), fontsize=9, color='#46556a')
    return fig


def accuracy_figure(plt, labels, selected, questions):
    fig, ax = plt.subplots(figsize=(7.0, 3.4 + 0.24 * len(labels)), layout='constrained')
    ax.set_title('Presnosť odpovedí na FinQA', loc='left', fontsize=15, fontweight='bold')
    style_y(ax, labels)
    ax.set_xlim(0, 108)
    ax.set_xticks(range(0, 101, 20))
    ax.set_xlabel('Podiel správnych odpovedí (%)')
    for offset, key, label, color in (
        (-0.17, 'presnost_striktna', 'Striktná', STRICT),
        (0.17, 'presnost_normalizovana', 'Normalizovaná', NORMALIZED),
    ):
        values = [100 * float(row[key]) for row in selected.values()]
        bars = ax.barh([i + offset for i in range(len(labels))], values, height=0.28, color=color, label=label)
        ax.bar_label(bars, labels=[f'{v:.3g}'.replace('.', ',') for v in values], padding=4, fontsize=9)
    ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.22), ncols=2, frameon=False)
    fig.supxlabel(f'{questions} rôznych otázok v prvom dokončenom behu každého frameworku.\n'
                  'Normalizované skóre akceptuje aj zmenu mierky ×100 alebo ÷100.', fontsize=9, color='#46556a')
    return fig


def lengths_figure(plt, labels, selected, audit):
    data = [[(v, row['finish_reason']) for row in audit[run['beh']]
             if not row['error'] and row['token_source'] in TOKEN_SOURCES
             and (v := number(row['out_tokens'])) is not None] for run in selected.values()]
    if not any(data):
        return None
    fig, ax = plt.subplots(figsize=(7.2, 3.3 + 0.24 * len(labels)), layout='constrained')
    ax.set_title('Rozdelenie dĺžky odpovedí', loc='left', fontsize=15, fontweight='bold')
    style_y(ax, [f'{label} (n={len(rows)})' for label, rows in zip(labels, data)])
    ax.set_ylim(len(labels) - 0.5, -0.5)
    ax.set_xlabel('Výstupné tokeny na odpoveď')
    has_clip = False
    for i, rows in enumerate(data):
        if not rows:
            ax.text(0.02, i, 'bez údaja', transform=ax.get_yaxis_transform(), va='center')
            continue
        color = COLORS[i % len(COLORS)]
        ax.boxplot([v for v, _ in rows], positions=[i], orientation='horizontal', widths=0.44,
                   manage_ticks=False, patch_artist=True, boxprops={'facecolor': color, 'alpha': 0.6},
                   medianprops={'color': '#152333', 'linewidth': 1.6},
                   flierprops={'marker': '.', 'markersize': 4, 'alpha': 0.55})
        clipped = [v for v, reason in rows if reason == 'length']
        if clipped:
            ax.scatter(clipped, [i] * len(clipped), marker='x', color='#a5252a', s=55, zorder=4,
                       label='Orezané na limite' if not has_clip else None)
            has_clip = True
    ax.set_xlim(left=0)
    if has_clip:
        ax.legend(loc='upper right', frameon=False)
    fig.supxlabel('Prvý dokončený beh. Len odpovede s počtom tokenov zo servera.\n'
                  'Box: 25.–75. percentil; čiara: medián; fúzy: do 1,5-násobku rozpätia boxu.',
                  fontsize=9, color='#46556a')
    return fig


def categories_figure(plt, directory, labels, selected):
    by_run = defaultdict(dict)
    for row in read_csv(directory, 'kategorie.csv', ('beh', 'kategoria', 'pokusy', 'presnost_striktna')):
        by_run[row['beh']][row['kategoria']] = (int(row['pokusy']), float(row['presnost_striktna']))
    rows = [by_run[run['beh']] for run in selected.values()]
    categories = sorted(rows[0], key=lambda c: (-rows[0][c][0], c))
    counts = {c: rows[0][c][0] for c in categories}
    if not categories or any({c: v[0] for c, v in row.items()} != counts for row in rows):
        raise ValueError('Kategórie alebo počty otázok sa medzi zobrazenými behmi nezhodujú.')
    fig, ax = plt.subplots(figsize=(max(7.6, 1.05 * len(categories) + 2), 2.8 + 0.31 * len(labels)),
                           layout='constrained')
    ax.set_title('Striktná presnosť podľa kategórie', loc='left', fontsize=15, fontweight='bold', pad=12)
    values = [[row[c][1] for c in categories] for row in rows]
    heatmap = ax.imshow(values, vmin=0, vmax=1, cmap='Blues', aspect='auto')
    ax.set_xticks(range(len(categories)), [f'{c}\n(n={counts[c]})' for c in categories])
    ax.set_yticks(range(len(labels)), labels)
    ax.tick_params(length=0)
    for i, row in enumerate(values):
        for j, value in enumerate(row):
            ax.text(j, i, f'{round(value * counts[categories[j]])}/{counts[categories[j]]}',
                    ha='center', va='center', color='white' if value >= 0.68 else '#162535')
    legend = fig.colorbar(heatmap, ax=ax, pad=0.03, ticks=[0, 0.25, 0.5, 0.75, 1])
    legend.ax.set_yticklabels(['0 %', '25 %', '50 %', '75 %', '100 %'])
    fig.supxlabel('Správne / všetky otázky v kategórii; prvý dokončený beh.', fontsize=9, color='#46556a')
    return fig


def render(plt, directory, out):
    groups, runs, selected, audit = load_series(directory)
    labels = [FRAMEWORKS.get(name, name) for name in runs]
    totals = [len(rows) for rows in runs.values()]
    questions = int(next(iter(selected.values()))['pokusy'])
    energy = aggregate_metric(groups, 'energia_na_spravnu_striktne_J')
    sources = {row.get('zdroj_vykonu') or '' for rows in runs.values() for row in rows
               if row.get('energia_na_spravnu_striktne_J')}
    if len(sources) > 1:
        raise ValueError('Zdroje merania energie sa líšia; ich hodnoty nemožno porovnať v jednom grafe.')
    source = next(iter(sources), '')
    energy_note = f'Zdroj energie: {source}.' if source else ''
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10, 'pdf.fonttype': 42,
                         'axes.edgecolor': '#bac5d0', 'figure.facecolor': 'white'})
    figures = {
        '01_presnost': accuracy_figure(plt, labels, selected, questions),
        '02_cena_spravnej_odpovede': metric_figure(plt, 'Náklady na striktne správnu odpoveď', labels, totals, [
            ('Čas', 's / správna odpoveď', aggregate_metric(groups, 'cas_na_spravnu_striktne_s'), 2),
            ('Energia', 'J / správna odpoveď', energy, 1),
        ], 'Len merané požiadavky vrátane nesprávnych odpovedí. ' + energy_note),
        '03_ttft_a_generovanie': metric_figure(plt, 'Čas do prvého tokenu a rýchlosť generovania', labels, totals, [
            ('Medián TTFT v behu', 's', aggregate_metric(groups, 'ttft_median_s'), 3),
            ('Generovanie po prvom tokene', 'tokeny / s', aggregate_metric(groups, 'generovanie_tok_s'), 1),
        ], 'Rýchlosť generovania je odhad z času klienta a počtu tokenov zo servera.'),
        '04_dlzka_odpovedi': lengths_figure(plt, labels, selected, audit),
        '05_pamat': metric_figure(plt, 'Maximá zachytených vzoriek pamäte', labels, totals, [
            ('RSS sledovaných procesov', 'GiB', summary_metric(runs, 'max_proc_rss_mb', 1 / 1024), 2),
            ('Využitá pamäť GPU (celý systém)', 'GiB', summary_metric(runs, 'max_gpu_mem_mb', 1 / 1024), 2),
        ], 'Maximá počas meraných požiadaviek. RSS a pamäť GPU sa nesčítavajú.'),
        '06_kategorie': categories_figure(plt, directory, labels, selected),
    }
    out.mkdir(parents=True, exist_ok=True)
    for filename, fig in figures.items():
        if fig is None:
            print(f'Vynechané: {filename} (bez údajov).')
            continue
        fig.savefig(out / f'{filename}.pdf')
        fig.savefig(out / f'{filename}.png', dpi=300)
        plt.close(fig)
        print(f'{filename}.pdf / .png')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('analyza', type=Path, help='Priečinok CSV výstupov jednej analyzovanej série')
    parser.add_argument('--out', type=Path, help='Cieľový priečinok (predvolene <analyza>/grafy)')
    args = parser.parse_args()
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        parser.error('Chýba Matplotlib. Nainštalujte ho: python3 -m pip install "matplotlib>=3.10"')
    out = args.out or args.analyza / 'grafy'
    try:
        render(plt, args.analyza, out)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
    print(f'Grafy: {out.resolve()}')


if __name__ == '__main__':
    main()
