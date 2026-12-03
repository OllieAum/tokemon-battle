"""Exercise the browser's real filtering code and the bundled PokéAPI data."""

import json
import re
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient


def test_type_data_in_page(app_main):
    html = TestClient(app_main.app).get("/").text
    data = json.loads(re.search(r"const GAME = (\{.*?\});", html).group(1))
    types = data["pokemonTypes"]
    assert len(types) == 1351
    assert types["6"] == ["fire", "flying"]
    assert types["25"] == ["electric"]
    assert types["144"] == ["ice", "flying"]  # Legendary, absent from the training pool.
    assert all(1 <= len(ts) <= 2 and set(ts) <= set(data["types"]) for ts in types.values())


def test_browser_type_filters(app_main):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required to exercise the browser JavaScript")
    html = TestClient(app_main.app).get("/").text
    script = html.split("<script>", 1)[1].split("</script>", 1)[0]
    declarations = script[script.index("const TYPE =") : script.index("let watching =")]
    filters = script[script.index("const view =") : script.index("/* ---------- 포켓몬 상세")]
    normalize = script[script.index("function pokemonTypes(") : script.index("function setMons(")]
    checks = r"""
const assert = require('node:assert/strict');
const localStorage = {getItem: () => null, setItem: () => {}};
let prefs = {nick: {'1': '불친구'}, fav: {'1': true}};
let me = {mons: [
  {uid: 1, id: 6, name: '리자몽', types: ['fire', 'flying'], ability: 'blaze', level: 50},
  {uid: 2, id: 7, name: '꼬부기', types: ['water'], ability: 'torrent', level: 20},
  {uid: 3, id: 25, name: '피카츄', types: ['electric'], ability: 'static', level: 30},
]};
let picks = [0, 2], buttons = [];
const app = {querySelectorAll: () => buttons};
const document = {getElementById: () => null};
refreshGrid = () => {};
const click = dataset => {
  const b = {dataset}; buttons = [b]; bindTools(); b.onclick();
};
assert.deepEqual(pokemonTypes(6, []), ['fire', 'flying']);
assert.deepEqual(pokemonTypes(25, undefined), ['electric']);
assert.deepEqual(pokemonTypes(26, ['electric', 'psychic']), ['electric', 'psychic']);
assert.deepEqual(visibleIdx(), [0, 1, 2]);
click({type: 'flying'});
assert.deepEqual(visibleIdx(), [0]);  // Secondary type matches.
click({type: 'water'});
assert.deepEqual(visibleIdx(), [0, 1]);  // Selected types use OR.
click({type: 'flying'});
assert.deepEqual(visibleIdx(), [1]);
click({type: 'water'});
assert.deepEqual(visibleIdx(), [0, 1, 2]);
click({type: 'fire'});
click({type: 'flying'});
assert.deepEqual(visibleIdx(), [0]);  // No duplicate cards.
click({type: 'water'});
view.q = '불친구'; view.abil.add('blaze'); view.favOnly = true;
assert.deepEqual(visibleIdx(), [0]);  // Other filters use AND.
click({alltypes: '1'});
assert.equal(view.types.size, 0);
assert.equal(view.q, '불친구');
assert.deepEqual(visibleIdx(), [0]);
click({type: 'water'});
assert.deepEqual(visibleIdx(), []);
assert.match(cardsHTML(), /조건에 맞는 포켓몬이 없어요/);
click({clear: '1'});
assert.equal(view.types.size, 0); assert.equal(view.abil.size, 0);
assert.equal(view.q, ''); assert.equal(view.favOnly, false);
view.sort = 'level';
assert.deepEqual(visibleIdx(), [0, 2, 1]);
assert.deepEqual(picks, [0, 2]);  // Filtering/sorting preserves team indices.
assert.deepEqual(me.mons.map(m => m.id), [6, 7, 25]);
assert.match(toolsHTML(), /data-type="fire"[^>]*>불꽃<small>1/);
assert.match(toolsHTML(), /data-type="flying"[^>]*>비행<small>1/);
assert.match(toolsHTML(), /data-type="ice"[^>]*>얼음<small>0/);
me.mons = [];
assert.deepEqual(visibleIdx(), []);
"""
    result = subprocess.run(
        [node, "-e", declarations + normalize + filters + checks],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
