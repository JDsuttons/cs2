const { Helpers } = require("../helpers")
const { demoFile, ptFileName } = require("../env.js")

const { parseEvent, parseTicks, parseHeader } = require('@laihoe/demoparser2')

const helpers = new Helpers()
const data = helpers.readDemoFile(demoFile)

const mapName = parseHeader(data).map_name
const gameEndTick = Math.max(...parseEvent(data, "round_end").map(x => x.tick))

const fields = ["4k_rounds_total", "ace_rounds_total", "deaths_total", "headshot_kills_total", "kills_total", "mvps", "score", "team_clan_name", "team_rounds_total"]
const header = [...fields, "map_name"]

const scoreboard = parseTicks(data, fields, [gameEndTick])
const content = scoreboard.map(row => helpers.buildRow(header, { ...row, map_name: mapName }))

const csvContent = header.join(",") + "\n" + content.join("\n")

helpers.writeCsv(ptFileName, csvContent)
console.log(content)
