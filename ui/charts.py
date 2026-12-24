"""Графики отчёта."""

import pandas as pd
import streamlit as st

# Уровни упорядочены, поэтому это один цвет разной силы, а «нет данных» — серый.
# Контраст проверен отдельно для светлого и тёмного фона.
_COLORS = {
    "light": ["#3F3399", "#7F70DC", "#BDB3F2", "#D3CFDD"],
    "dark": ["#E3DDFF", "#A799F5", "#6A5CC4", "#464058"],
}


def level_bars(rows: pd.DataFrame, levels: list[str], alt: str) -> None:
    """Горизонтальные полосы: строка — группа, части — сколько записей каждого уровня.

    `rows` содержит колонку «Группа» и по колонке на каждый уровень.
    """
    dark = st.context.theme.type == "dark"
    colors, surface = _COLORS["dark" if dark else "light"], "#14111F" if dark else "#F5F2FA"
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
