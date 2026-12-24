import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const base = new URL("../../custom_components/griddispatch/", import.meta.url);
const load = async (name) => {
  const code = await readFile(new URL(`frontend/${name}`, base), "utf8");
  return import(`data:text/javascript,${encodeURIComponent(code)}`);
};
const { esc, move, power, usage } = await load("util.js");
const { texts } = await load("i18n.js");

test("power", () => {
  assert.equal(power(950, "de"), "950 W");
  assert.equal(power(2345, "de"), "2,3 kW");
  assert.equal(power(null, "de"), null);
});

test("move keeps the values and only reports changes", () => {
  const loads = [1, 2, 3].map((n) => ({ id: `${n}`, priority: n * 10 }));
  const changed = move(loads, "3", -1).map(({ load, priority }) => [load.id, priority]);
  assert.deepEqual(changed, [["3", 20], ["2", 30]]);
  assert.deepEqual(move(loads, "1", -1), []);
});

test("move renumbers equal priorities", () => {
  const loads = ["a", "b"].map((id) => ({ id, priority: 50 }));
  const values = Object.fromEntries(move(loads, "b", -1).map((m) => [m.load.id, m.priority]));
  assert.ok(values.b < values.a);
});

test("usage and esc", () => {
  assert.deepEqual(usage({ used: 200, max: 100 }), { width: 100, over: true });
  assert.equal(usage({ used: null, max: 100 }), null);
  assert.ok(!esc('<a b="c">').match(/[<>"]/));
});

test("panel and integration use the same words", async () => {
  for (const language of ["en", "de"]) {
    const file = JSON.parse(await readFile(new URL(`translations/${language}.json`, base), "utf8"));
    assert.deepEqual(texts(language).reasons, file.entity.sensor.status.state);
    assert.deepEqual(texts(language).modes, file.entity.select.mode.state);
    assert.deepEqual(Object.keys(texts(language)), Object.keys(texts("en")));
  }
});
