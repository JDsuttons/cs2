const { Helpers } = require("../helpers")
const { demoFile, pdFileName } = require("../env.js")

const { parseEvent, parseHeader } = require('@laihoe/demoparser2')

const helpers = new Helpers()
const data = helpers.readDemoFile(demoFile)

const mapName = parseHeader(data).map_name

const kills = parseEvent(data, "player_death", ["active_weapon_name", "is_warmup_period", "total_rounds_played"])

const header = helpers.playerDeathsHeader()
const content = kills.map(kill => helpers.buildRow(header, { ...kill, map_name: mapName }))

const csvContent = header.join(",") + "\n" + content.join("\n")

helpers.writeCsv(pdFileName, csvContent)

console.log(kills)
console.log(mapName)
