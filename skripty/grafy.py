#!/usr/bin/env python3
"""Nakreslí grafy do práce z priečinkov, ktoré vytvorila analyza.py. Modely sa nespúšťajú.

Použitie:
  python3 skripty/grafy.py <analyza_1> <analyza_2> ... [--out <priečinok>]

Zadať sa dajú naraz série z PC aj z Macu. Graf, ku ktorému chýbajú dáta, sa vynechá.
"""

import argparse
import csv
import math
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent.parent

# Názvy platforiem v súboroch suhrn.csv
PC = "rtx4090-gpu0"
MAC = "m5"

DATASETS = {"finqa": "FinQA", "booksql": "BookSQL"}

# Poradie v slovníkoch je aj poradie v grafoch
FRAMEWORKS = {
    "llama.cpp": "llama.cpp",
    "ollama": "Ollama",
    "lmstudio": "LM Studio",
    "mlx-lm": "MLX-LM",
    "vllm": "vLLM",
}
MODELS = {
    "gemma4-e4b": "Gemma 4 E4B",
    "qwen3.5-9b": "Qwen3.5-9B",
    "gemma4-26b-a4b": "Gemma 4 26B A4B",
    "qwen3.6-35b-a3b": "Qwen3.6-35B-A3B",
    "qwen3.6-27b": "Qwen3.6-27B",
    "gemma4-31b": "Gemma 4 31B",
}
MODEL_TYPES = {
    "gemma4-e4b": "malý dense",
    "qwen3.5-9b": "malý dense",
    "gemma4-26b-a4b": "MoE",
    "qwen3.6-35b-a3b": "MoE",
    "qwen3.6-27b": "veľký dense",
    "gemma4-31b": "veľký dense",
}

# Tieto dva modely boli merané na všetkých frameworkoch a na oboch počítačoch
SMALL_MODELS = ["gemma4-e4b", "qwen3.5-9b"]

# Každý typ modelu má vlastnú farbu aj značku, aby sa dal rozoznať aj v čiernobielej tlači
TYPE_COLORS = {"malý dense": "#3f7ddb", "MoE": "#e57b43", "veľký dense": "#3aa584"}
TYPE_MARKERS = {"malý dense": "o", "MoE": "s", "veľký dense": "^"}

SAME_WEIGHTS = "Q4_K_M"  # rovnaký súbor GGUF v llama.cpp, Ollama a LM Studio
SAME_WEIGHTS_COLOR = "#3f7ddb"
OTHER_WEIGHTS_COLOR = "#a6a6a6"
MAC_COLOR = "#b0b0b0"
PC_COLOR = "#404040"
GRID_COLOR = "#e9e9e9"
TEXT_COLOR = "#222222"

WIDTH = 6.1  # šírka textu v šablóne práce v palcoch

# Stĺpce zo suhrn.csv, z ktorých sa počíta priemer opakovaní
METRICS = [
    "presnost_striktna",
    "generovanie_tok_s",
    "cas_na_otazku_s",
    "cas_na_spravnu_striktne_s",
    "energia_na_otazku_J",
    "energia_na_spravnu_striktne_J",
    "pamat_modelu_mb",
]


# ---------- Načítanie dát ----------


def read_csv(path):
    """Načíta CSV súbor ako zoznam riadkov."""

    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def model_of(run):
    """Vyberie model z názvu behu (dátum_čas_platforma_framework_model_...)."""

    return run.split("_")[4]


def load_questions(directory):
    """Načíta poradie otázok každého behu ako questions[názov behu] = zoznam ID."""

    questions = {}

    for row in read_csv(directory / "audit_odpovedi.csv"):
        if row["beh"] not in questions:
            questions[row["beh"]] = []
        questions[row["beh"]].append(row["question_id"])

    return questions


def load_runs(directories):
    """Načíta dokončené behy a overí, že behy jedného datasetu mali rovnaké otázky."""

    runs = []
    names = []
    first_questions = {}

    for directory in directories:
        questions = load_questions(directory)

        for row in read_csv(directory / "suhrn.csv"):
            name = row["beh"]

            if row["stav"] != "completed" or row["pokusy"] != row["planovane"]:
                print(f"Vynechaný nedokončený beh: {name}")
                continue

            if name in names:
                raise ValueError(f"Beh {name} je zadaný viackrát.")
            names.append(name)

            # Prvý beh datasetu určí otázky, ostatné behy sa porovnajú s ním
            dataset = row["dataset"]
            if dataset not in first_questions:
                first_questions[dataset] = questions[name]
            if questions[name] != first_questions[dataset]:
                raise ValueError(
                    f"{name}: iné otázky ako ostatné behy datasetu {dataset}."
                )

            runs.append(row)

    if len(runs) == 0:
        raise ValueError("Zadané série neobsahujú žiadny dokončený beh.")

    return runs


def average_runs(runs):
    """Spojí opakovania. Vráti results[(platforma, dataset, model, framework)] = priemery metrík."""

    groups = {}
    for row in runs:
        key = (row["platforma"], row["dataset"], model_of(row["beh"]), row["framework"])
        if key not in groups:
            groups[key] = []
        groups[key].append(row)

    results = {}
    for key, rows in groups.items():
        result = {
            "opakovania": len(rows),
            "otazky": int(rows[0]["pokusy"]),
            "kvantizacia": rows[0]["kvantizacia"],
        }

        for row in rows:
            if row["kvantizacia"] != result["kvantizacia"]:
                raise ValueError(f"{key}: opakovania majú rôznu kvantizáciu.")

        for metric in METRICS:
            values = []
            for row in rows:
                if row[metric] != "":
                    values.append(float(row[metric]))

            # Priemer iba z časti opakovaní by bol zavádzajúci
            if len(values) == len(rows):
                result[metric] = mean(values)
            else:
                result[metric] = None

        if len(rows) < 2:
            print(f"Pozor, iba jedno opakovanie: {' / '.join(key)}")

        results[key] = result

    return results


def confidence_interval(accuracy, count):
    """Vypočíta 95 % Wilsonov interval spoľahlivosti pre podiel správnych odpovedí."""

    z = 1.96  # hodnota normálneho rozdelenia pre 95 %
    base = 1 + z**2 / count
    center = (accuracy + z**2 / (2 * count)) / base
    half = (
        z * math.sqrt(accuracy * (1 - accuracy) / count + z**2 / (4 * count**2)) / base
    )

    return center - half, center + half


def write_values(results, path):
    """Uloží priemery do CSV, aby sa dali použiť v tabuľkách a skontrolovať s grafmi."""

    header = [
        "platforma",
        "dataset",
        "model",
        "framework",
        "kvantizacia",
        "opakovania",
        "otazky",
    ] + METRICS

    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)

        for key in sorted(results):
            result = results[key]
            row = list(key)

            for column in header[4:]:
                row.append(result[column])

            writer.writerow(row)


# ---------- Spoločné funkcie pre kreslenie ----------


def format_number(value, decimals):
    """Zapíše číslo po slovensky: desatinná čiarka a medzera medzi tisícmi."""

    text = f"{value:,.{decimals}f}"
    text = text.replace(",", "\u00a0")  # medzera, na ktorej sa nezalomí riadok

    return text.replace(".", ",")


def axis_number(value, position):
    """Zapíše číslo na osi grafu. Poradie čísla (position) pridáva Matplotlib, tu ho netreba."""

    return format_number(value, 0)


def write_label(ax, text, x, y):
    """Napíše hodnotu kúsok vpravo od bodu alebo konca stĺpca."""

    ax.annotate(
        text,
        (x, y),
        xytext=(4, 0),
        textcoords="offset points",
        va="center",
        color=TEXT_COLOR,
        bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.8},
    )


def models_with(results, dataset, metric):
    """Vráti modely, ktoré majú na PC v llama.cpp nameranú danú metriku."""

    models = []

    for model in MODELS:
        result = results.get((PC, dataset, model, "llama.cpp"))

        if result is not None and result[metric] is not None:
            models.append(model)

    return models


def set_model_rows(ax, models):
    """Každý model dostane jeden riadok, prvý model je hore."""

    labels = []
    for model in models:
        labels.append(MODELS[model])

    ax.set_yticks(range(len(models)), labels)
    ax.set_ylim(len(models) - 0.4, -0.6)


def add_grid(ax):
    """Pridá zvislé čiary mriežky, ktoré sú schované za dátami."""

    ax.grid(axis="x", color=GRID_COLOR, linewidth=0.8)
    ax.set_axisbelow(True)


def add_type_legend(plt, fig, with_markers):
    """Pridá pod graf legendu s typmi modelov."""

    handles = []

    for model_type in TYPE_COLORS:
        marker = "s"

        if with_markers:
            marker = TYPE_MARKERS[model_type]

        handle = plt.Line2D(
            [],
            [],
            linestyle="",
            marker=marker,
            color=TYPE_COLORS[model_type],
            label=model_type,
        )

        handles.append(handle)

    fig.legend(
        handles=handles, ncols=len(handles), loc="outside lower center", frameon=False
    )


def add_color_legend(plt, fig, colors, title=None):
    """Pridá pod graf legendu, colors je slovník text = farba."""

    handles = []
    for text in colors:
        handles.append(plt.Rectangle((0, 0), 1, 1, color=colors[text], label=text))

    fig.legend(
        handles=handles,
        ncols=len(handles),
        loc="outside lower center",
        frameon=False,
        title=title,
        title_fontsize=7,
    )


# ---------- Grafy modelov na PC ----------


def draw_accuracy(plt, results):
    """Graf 1: presnosť modelov s 95 % intervalom, oba datasety na jednej osi."""

    models = models_with(results, "finqa", "presnost_striktna")
    if len(models) == 0:
        return None

    fig, ax = plt.subplots(figsize=(WIDTH, 2.7), layout="constrained")

    for dataset in DATASETS:
        points = []

        for y in range(len(models)):
            result = results.get((PC, dataset, models[y], "llama.cpp"))
            if result is None:
                continue

            model_type = MODEL_TYPES[models[y]]
            color = TYPE_COLORS[model_type]
            accuracy = 100 * result["presnost_striktna"]
            low, high = confidence_interval(
                result["presnost_striktna"], result["otazky"]
            )

            ax.plot(
                [100 * low, 100 * high], [y, y], color=color, linewidth=2.2, alpha=0.45
            )
            ax.plot(
                accuracy,
                y,
                TYPE_MARKERS[model_type],
                color=color,
                markersize=7,
                markeredgecolor="white",
            )
            write_label(ax, format_number(accuracy, 1), 100 * high, y)
            points.append(accuracy)

        # Názov datasetu je nad stredom jeho bodov
        if len(points) > 0:
            ax.text(
                mean(points),
                -0.85,
                DATASETS[dataset],
                ha="center",
                fontsize=9,
                fontweight="bold",
            )

    set_model_rows(ax, models)
    add_grid(ax)
    ax.set_xlim(0, 100)
    ax.set_xlabel("správne odpovede (%)")
    add_type_legend(plt, fig, with_markers=True)

    return fig


def draw_energy(plt, results):
    """Graf 2: energia na jednu správnu odpoveď, každý dataset má vlastný panel."""

    metric = "energia_na_spravnu_striktne_J"
    models = models_with(results, "finqa", metric)
    if len(models) == 0:
        return None

    # Spoločná os, aby sa dali porovnať aj datasety medzi sebou
    fig, axes = plt.subplots(
        1, 2, figsize=(WIDTH, 2.6), layout="constrained", sharex=True, sharey=True
    )
    highest = 0

    for ax, dataset in zip(axes, DATASETS):
        for y in range(len(models)):
            result = results.get((PC, dataset, models[y], "llama.cpp"))
            if result is None or result[metric] is None:
                continue

            value = result[metric]
            ax.barh(y, value, height=0.58, color=TYPE_COLORS[MODEL_TYPES[models[y]]])
            write_label(ax, format_number(value, 0), value, y)
            highest = max(highest, value)

        ax.set_title(DATASETS[dataset])
        ax.set_xlabel("energia na správnu odpoveď (J)")
        ax.xaxis.set_major_formatter(axis_number)
        set_model_rows(ax, models)
        add_grid(ax)

    axes[0].set_xlim(0, 1.22 * highest)  # miesto pre číslo za najdlhším stĺpcom
    add_type_legend(plt, fig, with_markers=False)

    return fig


def draw_memory(plt, results):
    """Graf 6: pamäť modelov na grafickej karte a bežné veľkosti kariet."""

    metric = "pamat_modelu_mb"
    models = models_with(results, "finqa", metric)
    if len(models) == 0:
        return None

    fig, ax = plt.subplots(figsize=(WIDTH, 2.7), layout="constrained")

    for size in [8, 16, 24]:
        ax.axvline(size, color="#666666", linewidth=1.1, linestyle="--", zorder=0)
        ax.text(size, -0.75, f"{size} GB", ha="center", color="#555555")

    for y in range(len(models)):
        result = results[(PC, "finqa", models[y], "llama.cpp")]
        value = result[metric] / 1024  # MiB na GiB
        ax.barh(y, value, height=0.58, color=TYPE_COLORS[MODEL_TYPES[models[y]]])
        write_label(ax, format_number(value, 1), value, y)

    set_model_rows(ax, models)
    ax.set_xlim(0, 27)
    ax.set_xlabel("pamäť grafickej karty (GiB)")
    add_type_legend(plt, fig, with_markers=False)

    return fig


# ---------- Grafy frameworkov a počítačov ----------


def draw_frameworks(plt, results, platform):
    """Grafy 3 a 4: presnosť, čas a energia frameworkov na jednom počítači (FinQA)."""

    # Riadky grafu: pre každý model nadpis a pod ním jeho frameworky
    rows = []
    headings = []
    y = 0
    for model in SMALL_MODELS:
        heading_y = y
        y += 0.8
        for framework in FRAMEWORKS:
            result = results.get((platform, "finqa", model, framework))
            if result is not None:
                rows.append((y, framework, result))
                y += 1
        if y > heading_y + 0.8:
            headings.append((heading_y, model))

    if len(rows) == 0:
        return None

    panels = [
        ("presnost_striktna", "správne odpovede (%)", 100, 1),
        ("cas_na_otazku_s", "čas na otázku (s)", 1, 2),
        ("energia_na_otazku_J", "energia na otázku (J)", 1, 0),
    ]
    height = 0.9 + 0.23 * y
    fig, axes = plt.subplots(
        1, 3, figsize=(WIDTH, height), layout="constrained", sharey=True
    )
    other_weights = []

    for ax, (metric, title, scale, decimals) in zip(axes, panels):
        highest = 0

        for row_y, framework, result in rows:
            color = SAME_WEIGHTS_COLOR
            if result["kvantizacia"] != SAME_WEIGHTS:
                color = OTHER_WEIGHTS_COLOR
                if result["kvantizacia"] not in other_weights:
                    other_weights.append(result["kvantizacia"])

            if result[metric] is None:
                continue

            value = scale * result[metric]
            ax.barh(row_y, value, height=0.62, color=color)
            write_label(ax, format_number(value, decimals), value, row_y)
            highest = max(highest, value)

        ax.set_title(title, loc="left", fontsize=8.5)
        ax.set_xlim(0, 1.32 * highest)
        ax.set_xticks([])  # hodnoty sú napísané pri stĺpcoch
        ax.spines[["bottom", "left"]].set_visible(False)

    positions = []
    labels = []
    for row_y, framework, result in rows:
        positions.append(row_y)
        labels.append(FRAMEWORKS[framework])
    axes[0].set_yticks(positions, labels)
    axes[0].set_ylim(y - 0.4, -0.4)

    for heading_y, model in headings:
        axes[0].annotate(
            MODELS[model],
            (0, heading_y),
            xytext=(-46, 0),
            textcoords="offset points",
            va="center",
            fontweight="bold",
            annotation_clip=False,
        )

    colors = {"rovnaký súbor GGUF Q4": SAME_WEIGHTS_COLOR}
    if len(other_weights) > 0:
        colors[f"iné váhy ({', '.join(other_weights)})"] = OTHER_WEIGHTS_COLOR
    add_color_legend(plt, fig, colors)

    return fig


def draw_mac_and_pc(plt, results):
    """Graf 5: rovnaký model a framework (llama.cpp, FinQA) na Macu a na PC."""

    # Porovnať sa dá iba model, ktorý bol meraný na oboch počítačoch
    models = []
    for model in SMALL_MODELS:
        if (MAC, "finqa", model, "llama.cpp") in results and (
            PC,
            "finqa",
            model,
            "llama.cpp",
        ) in results:
            models.append(model)
    if len(models) == 0:
        return None

    panels = [
        ("generovanie_tok_s", "rýchlosť (tok/s)", 0),
        ("cas_na_spravnu_striktne_s", "čas na správnu (s)", 1),
        ("energia_na_spravnu_striktne_J", "energia na správnu (J)*", 0),
    ]
    computers = [(MAC, -0.21, MAC_COLOR), (PC, 0.21, PC_COLOR)]
    fig, axes = plt.subplots(
        1, 3, figsize=(WIDTH, 2.3), layout="constrained", sharey=True
    )

    for ax, (metric, title, decimals) in zip(axes, panels):
        highest = 0

        for y in range(len(models)):
            for platform, shift, color in computers:
                value = results[(platform, "finqa", models[y], "llama.cpp")][metric]
                if value is None:
                    continue
                ax.barh(y + shift, value, height=0.38, color=color)
                write_label(ax, format_number(value, decimals), value, y + shift)
                highest = max(highest, value)

        ax.set_title(title, loc="left", fontsize=8.5)
        ax.set_xlim(0, 1.3 * highest)
        ax.set_xticks([])  # hodnoty sú napísané pri stĺpcoch
        ax.spines["bottom"].set_visible(False)

    set_model_rows(axes[0], models)
    add_color_legend(
        plt,
        fig,
        {"MacBook Pro M5": MAC_COLOR, "PC s RTX 4090": PC_COLOR},
        title="* Mac: CPU + GPU + ANE, PC: iba GPU. Porovnanie energie je orientačné.",
    )

    return fig


# ---------- Spustenie ----------


def save_charts(plt, results, out):
    """Nakreslí všetky grafy a uloží ich ako PDF (do práce) a PNG (na prezeranie)."""

    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 8,
            "axes.titlesize": 9,
            "axes.titleweight": "bold",
            "axes.edgecolor": "#a8a8a8",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "xtick.major.size": 0,
            "ytick.major.size": 0,
            "pdf.fonttype": 42,  # text v PDF ostane textom
        }
    )

    charts = {
        "01_presnost": draw_accuracy(plt, results),
        "02_energia": draw_energy(plt, results),
        "03_frameworky_pc": draw_frameworks(plt, results, PC),
        "04_frameworky_mac": draw_frameworks(plt, results, MAC),
        "05_mac_a_pc": draw_mac_and_pc(plt, results),
        "06_pamat": draw_memory(plt, results),
    }

    out.mkdir(parents=True, exist_ok=True)
    write_values(results, out / "hodnoty.csv")

    for name, fig in charts.items():
        if fig is None:
            print(f"Vynechané: {name} (chýbajú dáta)")
            continue
        fig.savefig(out / f"{name}.pdf")
        fig.savefig(out / f"{name}.png", dpi=300)
        plt.close(fig)
        print(f"Uložené: {name}")


def main():
    parser = argparse.ArgumentParser(
        description="Nakreslí grafy do práce z výstupov analyza.py."
    )
    parser.add_argument(
        "analyza", type=Path, nargs="+", help="Priečinky v analyza_out/"
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=ROOT / "analyza_out" / "grafy",
        help="Kam sa grafy uložia",
    )
    args = parser.parse_args()

    try:
        import matplotlib

        matplotlib.use("Agg")  # kreslí sa do súborov, okno netreba
        import matplotlib.pyplot as plt
    except ImportError:
        parser.error("Chýba Matplotlib. Inštalácia: python3 -m pip install matplotlib")

    try:
        results = average_runs(load_runs(args.analyza))
        save_charts(plt, results, args.out)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))

    print(f"Grafy sú v {args.out}")


if __name__ == "__main__":
    main()
