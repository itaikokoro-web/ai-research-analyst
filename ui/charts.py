"""Графики отчёта."""

import pandas as pd
import streamlit as st

# Уровни упорядочены, поэтому это один цвет разной силы, а «нет данных» — серый.
# Контраст проверен отдельно для светлого и тёмного фона.
_COLORS = {
    "light": ["#3B3AA8", "#7472E0", "#A9A8EC", "#C9CAD3"],
    "dark": ["#C9C8FF", "#8E8CF0", "#5F5DD0", "#4A4C5A"],
}


def level_bars(rows: pd.DataFrame, levels: list[str], alt: str) -> None:
    """Горизонтальные полосы: строка — группа, части — сколько записей каждого уровня.

    `rows` содержит колонку «Группа» и по колонке на каждый уровень.
    """
    dark = st.context.theme.type == "dark"
    colors, surface = _COLORS["dark" if dark else "light"], "#0B0C11" if dark else "#FFFFFF"
    st.echarts_chart(
        {
            # Во вкладке, открытой в фоне, анимация замирает на полпути.
            "animation": False,
            "legend": {"top": 0, "left": 0, "itemWidth": 12, "itemHeight": 12},
            "tooltip": {"trigger": "axis", "axisPointer": {"type": "shadow"}},
            "grid": {"top": 40, "left": 8, "right": 16, "bottom": 8, "containLabel": True},
            "dataset": {"source": rows},
            "xAxis": {"type": "value", "minInterval": 1},
            "yAxis": {
                "type": "category", "inverse": True, "axisTick": {"show": False},
                "axisLabel": {"width": 215, "overflow": "break"},
            },
            "series": [
                {
                    "type": "bar", "name": level, "stack": "all", "barMaxWidth": 18,
                    "encode": {"x": level, "y": "Группа"},
                    # Тонкая линия цвета фона разделяет соседние части.
                    "itemStyle": {"color": color, "borderColor": surface, "borderWidth": 1},
                }
                for level, color in zip(levels, colors)
            ],
        },
        height=70 + 36 * len(rows),
        alt=alt,
    )
