const path = require("path")
const { buildConfig, outputDir } = require("../env")
const { Helpers } = require("../helpers")
const { loadDemo } = require("./loadDemo")
const { EVENTS } = require("./events")

const helpers = new Helpers()

function runSingleDemo(demoName, eventKey){
    const config = buildConfig(demoName)
    const demo = loadDemo(config.demoFile)

    const keys = eventKey ? [eventKey] : Object.keys(EVENTS)
    const results = []

    for (const key of keys) {
        const event = EVENTS[key]
        if (!event) {
            throw new Error(`Unknown event "${key}". Known events: ${Object.keys(EVENTS).join(", ")}`)
        }

        const rows = event.extract(demo)
        const csvContent = event.columns.join(",") + "\n" + rows.map(row => helpers.buildRow(event.columns, row)).join("\n")
        const outFile = path.join(outputDir, `${config.demoFileInfo}-${event.outputSuffix}.csv`)

        helpers.writeCsv(outFile, csvContent)
        results.push({ event: key, rows: rows.length, outFile })
    }

    return results
}

if (require.main === module) {
    const [demoNameArg, eventKeyArg] = process.argv.slice(2)
    const results = runSingleDemo(demoNameArg, eventKeyArg)
    for (const r of results) {
        console.log(`${r.event}: wrote ${r.rows} row(s) to ${r.outFile}`)
    }
}

module.exports = { runSingleDemo }
