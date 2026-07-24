const test = require("node:test")
const assert = require("node:assert/strict")
const fs = require("fs")
const path = require("path")
const os = require("os")
const { Helpers } = require("../../helpers")

const helpers = new Helpers()

test("escapeCsvValue leaves plain values untouched", () => {
    assert.equal(helpers.escapeCsvValue("de_ancient"), "de_ancient")
    assert.equal(helpers.escapeCsvValue(42), "42")
    assert.equal(helpers.escapeCsvValue(false), "false")
})

test("escapeCsvValue quotes and escapes values containing commas or quotes", () => {
    assert.equal(helpers.escapeCsvValue("Team, Inc."), '"Team, Inc."')
    assert.equal(helpers.escapeCsvValue('6" knife'), '"6"" knife"')
})

test("escapeCsvValue treats null/undefined as an empty field", () => {
    assert.equal(helpers.escapeCsvValue(undefined), "")
    assert.equal(helpers.escapeCsvValue(null), "")
})

test("toCsvRow joins values, quoting only where needed", () => {
    assert.equal(helpers.toCsvRow(["a", 1, "b,c", null]), 'a,1,"b,c",')
})

test("buildRow orders values by header regardless of the source object's key order", () => {
    const header = ["a", "b", "c"]
    const data = { c: 3, a: 1, b: "x,y" }
    assert.equal(helpers.buildRow(header, data), '1,"x,y",3')
})

test("buildRow fills keys missing from the source object with an empty field", () => {
    const header = ["a", "b", "map_name"]
    const data = { a: 1 }
    assert.equal(helpers.buildRow(header, data), "1,,")
})

test("playerDeathsHeader and gameHeader stay arrays (buildRow depends on header.map)", () => {
    assert.ok(Array.isArray(helpers.playerDeathsHeader()))
    assert.ok(Array.isArray(helpers.gameHeader()))
    assert.ok(helpers.playerDeathsHeader().includes("map_name"))
    assert.ok(helpers.gameHeader().includes("map_name"))
})

test("readDemoFile throws a clear error for a missing file", () => {
    assert.throws(
        () => helpers.readDemoFile("no-such-demo.dem"),
        /Demo file not found/
    )
})

test("writeCsv creates missing output directories before writing", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "cs2-helpers-"))
    const target = path.join(dir, "nested", "out.csv")

    helpers.writeCsv(target, "a,b\n1,2")

    assert.equal(fs.readFileSync(target, "utf8"), "a,b\n1,2")
    fs.rmSync(dir, { recursive: true, force: true })
})
