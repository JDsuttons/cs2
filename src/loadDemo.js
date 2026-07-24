const { parseHeader } = require("@laihoe/demoparser2")
const { Helpers } = require("../helpers")

const helpers = new Helpers()

function loadDemo(demoFile){
    const data = helpers.readDemoFile(demoFile)
    const header = parseHeader(data)
    return { data, header, mapName: header.map_name }
}

module.exports = { loadDemo }
