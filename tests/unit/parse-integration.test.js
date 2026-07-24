const test = require("node:test")
const assert = require("node:assert/strict")
const fs = require("fs")
const path = require("path")
const { Helpers } = require("../../helpers")
const { demoDir } = require("../../env")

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

test("parseHeader row has exactly one CSV field per header column", { skip }, () => {
    const { parseHeader } = require("@laihoe/demoparser2")
    const helpers = new Helpers()
    const data = fs.readFileSync(demoPath)

    const header = helpers.gameHeader()
    const parsed = parseHeader(data)
    const row = helpers.buildRow(header, parsed)
    const fields = splitCsvLine(row)

    assert.equal(fields.length, header.length)
    assert.equal(fields[header.indexOf("map_name")], parsed.map_name)
})

test("player_death rows stay aligned with the header once map_name is appended", { skip }, () => {
    const { parseEvent, parseHeader } = require("@laihoe/demoparser2")
    const helpers = new Helpers()
    const data = fs.readFileSync(demoPath)

    const mapName = parseHeader(data).map_name
    const kills = parseEvent(data, "player_death", ["active_weapon_name", "is_warmup_period", "total_rounds_played"])
    const header = helpers.playerDeathsHeader()

    assert.ok(kills.length > 0, "expected at least one player_death event in the fixture demo")

    for (const kill of kills) {
        const row = helpers.buildRow(header, { ...kill, map_name: mapName })
        const fields = splitCsvLine(row)
        assert.equal(fields.length, header.length)
        assert.equal(fields[header.indexOf("map_name")], mapName)
    }
})

test("scoreboard rows stay aligned with the header once map_name is appended", { skip }, () => {
    const { parseEvent, parseTicks, parseHeader } = require("@laihoe/demoparser2")
    const helpers = new Helpers()
    const data = fs.readFileSync(demoPath)

    const mapName = parseHeader(data).map_name
    const gameEndTick = Math.max(...parseEvent(data, "round_end").map(x => x.tick))
    const fields = ["4k_rounds_total", "ace_rounds_total", "deaths_total", "headshot_kills_total", "kills_total", "mvps", "score", "team_clan_name", "team_rounds_total"]
    const header = [...fields, "map_name"]

    const scoreboard = parseTicks(data, fields, [gameEndTick])
    assert.ok(scoreboard.length > 0, "expected at least one scoreboard row at game end")

    for (const row of scoreboard) {
        const csvRow = helpers.buildRow(header, { ...row, map_name: mapName })
        assert.equal(splitCsvLine(csvRow).length, header.length)
    }
})
