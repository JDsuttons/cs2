const test = require("node:test")
const assert = require("node:assert/strict")
const fs = require("fs")
const os = require("os")
const path = require("path")
const { runBatch, listDemoFiles } = require("../../src/batch")

// A fake loadDemo + a single-event registry stand in for the real native
// parser, so these tests exercise aggregation/demo_id-tagging/error
// resilience without needing an actual (multi-hundred-MB) demo file.
const fakeLoadDemo = (demoFile) => {
    const name = path.basename(demoFile)
    if (name === "bad.dem") {
        throw new Error("not a valid demo file")
    }
    return { data: null, header: { map_name: "de_inferno" }, mapName: "de_inferno" }
}

const fakeEvents = {
    player_death: {
        outputSuffix: "pd",
        seasonFile: "player_deaths.csv",
        columns: ["tick", "map_name"],
        extract(demo){
            return [{ tick: 1234, map_name: demo.mapName }]
        }
    }
}

function withTempDirs(fn){
    const demoDir = fs.mkdtempSync(path.join(os.tmpdir(), "cs2-batch-demos-"))
    const outputDir = fs.mkdtempSync(path.join(os.tmpdir(), "cs2-batch-out-"))
    try {
        return fn(demoDir, outputDir)
    } finally {
        fs.rmSync(demoDir, { recursive: true, force: true })
        fs.rmSync(outputDir, { recursive: true, force: true })
    }
}

test("listDemoFiles only picks up .dem files, case-insensitively, sorted", () => {
    withTempDirs((demoDir) => {
        fs.writeFileSync(path.join(demoDir, "b.dem"), "")
        fs.writeFileSync(path.join(demoDir, "a.DEM"), "")
        fs.writeFileSync(path.join(demoDir, "notes.txt"), "")

        assert.deepEqual(listDemoFiles(demoDir), ["a.DEM", "b.dem"])
    })
})

test("runBatch tags rows with demo_id and aggregates across every demo processed", () => {
    withTempDirs((demoDir, outputDir) => {
        fs.writeFileSync(path.join(demoDir, "match1.dem"), "")
        fs.writeFileSync(path.join(demoDir, "match2.dem"), "")

        const summary = runBatch({ demoDir, outputDir, loadDemo: fakeLoadDemo, events: fakeEvents })

        assert.equal(summary.total, 2)
        assert.equal(summary.succeeded, 2)
        assert.deepEqual(summary.failures, [])

        const csv = fs.readFileSync(path.join(outputDir, "player_deaths.csv"), "utf8").trim().split("\n")
        assert.equal(csv[0], "demo_id,tick,map_name")
        assert.deepEqual(csv.slice(1).sort(), ["match1,1234,de_inferno", "match2,1234,de_inferno"])
    })
})

test("runBatch keeps going after a bad demo and reports it in failures", () => {
    withTempDirs((demoDir, outputDir) => {
        fs.writeFileSync(path.join(demoDir, "good.dem"), "")
        fs.writeFileSync(path.join(demoDir, "bad.dem"), "")

        const progress = []
        const summary = runBatch({ demoDir, outputDir, loadDemo: fakeLoadDemo, events: fakeEvents, onProgress: e => progress.push(e) })

        assert.equal(summary.total, 2)
        assert.equal(summary.succeeded, 1)
        assert.equal(summary.failures.length, 1)
        assert.equal(summary.failures[0].fileName, "bad.dem")
        assert.match(summary.failures[0].error, /not a valid demo file/)

        assert.deepEqual(
            progress.map(p => [p.fileName, p.ok]).sort(),
            [["bad.dem", false], ["good.dem", true]]
        )

        // the bad demo must not show up in the aggregated output at all
        const csv = fs.readFileSync(path.join(outputDir, "player_deaths.csv"), "utf8").trim().split("\n")
        assert.equal(csv.length, 2)
        assert.equal(csv[1], "good,1234,de_inferno")
    })
})

test("runBatch writes an event's file with header-only content when no demos are found", () => {
    withTempDirs((demoDir, outputDir) => {
        const summary = runBatch({ demoDir, outputDir, loadDemo: fakeLoadDemo, events: fakeEvents })

        assert.equal(summary.total, 0)
        const csv = fs.readFileSync(path.join(outputDir, "player_deaths.csv"), "utf8")
        assert.equal(csv, "demo_id,tick,map_name\n")
    })
})
