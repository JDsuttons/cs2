const test = require("node:test")
const assert = require("node:assert/strict")
const { EVENTS } = require("../../src/events")

test("every registered event exposes the contract run.js and batch.js rely on", () => {
    for (const [key, event] of Object.entries(EVENTS)) {
        assert.equal(typeof event.outputSuffix, "string", `${key}.outputSuffix should be a string`)
        assert.ok(event.outputSuffix.length > 0, `${key}.outputSuffix should not be empty`)

        assert.equal(typeof event.seasonFile, "string", `${key}.seasonFile should be a string`)
        assert.match(event.seasonFile, /\.csv$/, `${key}.seasonFile should be a .csv filename`)

        assert.ok(Array.isArray(event.columns), `${key}.columns should be an array`)
        assert.ok(event.columns.length > 0, `${key}.columns should not be empty`)

        assert.equal(typeof event.extract, "function", `${key}.extract should be a function`)
    }
})

test("outputSuffix and seasonFile are unique across events (batch.js writes one file per event)", () => {
    const suffixes = Object.values(EVENTS).map(e => e.outputSuffix)
    const seasonFiles = Object.values(EVENTS).map(e => e.seasonFile)

    assert.equal(new Set(suffixes).size, suffixes.length, "duplicate outputSuffix would make single-demo CSVs overwrite each other")
    assert.equal(new Set(seasonFiles).size, seasonFiles.length, "duplicate seasonFile would make batch runs overwrite each other")
})

test("player_death and scoreboard columns end with map_name (batch.js/run.js both append it via extract)", () => {
    assert.equal(EVENTS.player_death.columns.at(-1), "map_name")
    assert.equal(EVENTS.scoreboard.columns.at(-1), "map_name")
})
