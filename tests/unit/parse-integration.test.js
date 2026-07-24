const test = require("node:test")
const assert = require("node:assert/strict")
const fs = require("fs")
const path = require("path")
const { demoDir } = require("../../env")
const { Helpers } = require("../../helpers")
const { loadDemo } = require("../../src/loadDemo")
const { EVENTS } = require("../../src/events")

const helpers = new Helpers()

// Splits a single CSV line the way a real CSV reader would, respecting
// double-quoted fields, so these tests catch delimiter/escaping bugs
// that a naive `.split(",")` would miss.
function splitCsvLine(line){
    const fields = []
    let current = ""
    let inQuotes = false

    for (let i = 0; i < line.length; i++) {
        const char = line[i]
        if (inQuotes) {
            if (char === '"') {
                if (line[i + 1] === '"') { current += '"'; i++ }
                else { inQuotes = false }
            } else {
                current += char
            }
        } else if (char === '"') {
            inQuotes = true
        } else if (char === ",") {
            fields.push(current)
            current = ""
        } else {
            current += char
        }
    }
    fields.push(current)
    return fields
}

const DEMO_NAME = "g080-anc"
const demoPath = path.join(demoDir, `${DEMO_NAME}.dem`)
const demoAvailable = fs.existsSync(demoPath)
const skip = demoAvailable ? false : "demo fixture not present locally (demos/ is gitignored and not checked out here)"

test("game_header row has exactly one CSV field per header column", { skip }, () => {
    const demo = loadDemo(demoPath)
    const { columns, extract } = EVENTS.game_header

    const [row] = extract(demo)
    const fields = splitCsvLine(helpers.buildRow(columns, row))

    assert.equal(fields.length, columns.length)
    assert.equal(fields[columns.indexOf("map_name")], demo.mapName)
})

test("player_death rows stay aligned with the header once map_name is appended", { skip }, () => {
    const demo = loadDemo(demoPath)
    const { columns, extract } = EVENTS.player_death

    const rows = extract(demo)
    assert.ok(rows.length > 0, "expected at least one player_death event in the fixture demo")

    for (const row of rows) {
        const fields = splitCsvLine(helpers.buildRow(columns, row))
        assert.equal(fields.length, columns.length)
        assert.equal(fields[columns.indexOf("map_name")], demo.mapName)
    }
})

test("scoreboard rows stay aligned with the header once map_name is appended", { skip }, () => {
    const demo = loadDemo(demoPath)
    const { columns, extract } = EVENTS.scoreboard

    const rows = extract(demo)
    assert.ok(rows.length > 0, "expected at least one scoreboard row at game end")

    for (const row of rows) {
        assert.equal(splitCsvLine(helpers.buildRow(columns, row)).length, columns.length)
    }
})
