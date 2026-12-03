"""Global type chart uses the same multipliers as the battle engine."""

import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient


def test_chart_controls_outside_game_screen(app_main):
    html = TestClient(app_main.app).get("/").text
    before, after = html.split('<main id="app"></main>', 1)
    assert 'id="open-type-chart"' in before
    assert '<dialog id="type-chart-dialog"' in after
    assert '<form method="dialog"><button autofocus>닫기</button></form>' in after


def test_chart_and_dual_type_calculator(app_main):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to exercise the browser JavaScript")
    html = TestClient(app_main.app).get("/").text
    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    declarations = script[script.index("const TYPE =") : script.index("let watching =")]
    multiplier = script[script.index("function effOn(") : script.index("/* 엔진 calc_stats")]
    chart = script[
        script.index("function typeMultiplierClass(") : script.index(
            "document.getElementById('open-type-chart').onclick"
        )
    ]
    checks = r"""
const assert = require('node:assert/strict');
const cells = [...typeChartHTML().matchAll(/<td class="([^"]+)">([\d.]+)배<\/td>/g)];
assert.equal(cells.length, 18 * 18);
GAME.types.forEach((attack, a) => GAME.types.forEach((defense, d) => {
  assert.equal(Number(cells[a * 18 + d][2]), GAME.chart[attack][defense] ?? 1);
}));
const controls = {
  'chart-attack': {}, 'chart-defense': {}, 'chart-defense2': {}, 'type-chart-result': {},
};
const document = {getElementById: id => controls[id]};
const check = (attack, defense, secondary, expected, cls) => {
  controls['chart-attack'].value = attack;
  controls['chart-defense'].value = defense;
  controls['chart-defense2'].value = secondary;
  updateTypeMatchup();
  const result = controls['type-chart-result'];
  assert.ok(result.textContent.endsWith(': ' + expected + '배'), result.textContent);
  assert.equal(result.className, 'type-result ' + cls);
};
check('fire', 'grass', '', 2, 'type-super');
check('rock', 'fire', 'flying', 4, 'type-super');
check('grass', 'fire', 'flying', 0.25, 'type-resist');
check('electric', 'water', 'ground', 0, 'type-immune');
check('fire', 'water', 'grass', 1, 'type-neutral');
check('fire', 'water', 'water', 0.5, 'type-resist');
check('normal', 'ghost', '', 0, 'type-immune');
"""
    result = subprocess.run(
        [node, "-e", declarations + multiplier + chart + checks], capture_output=True, text=True, timeout=15
    )
    assert result.returncode == 0, result.stderr
