const { Helpers } = require("../helpers")
const { demoFile, phFileName } = require("../env.js")

const { parseHeader } = require('@laihoe/demoparser2')

const helpers = new Helpers()
const data = helpers.readDemoFile(demoFile)

const header = helpers.gameHeader()
const parsedContent = parseHeader(data)

const csvContent = header.join(",") + "\n" + helpers.buildRow(header, parsedContent)

helpers.writeCsv(phFileName, csvContent)

console.log(parsedContent.map_name)
