const test = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const vm = require("node:vm");

function render(video_id) {
    const image = {};
    const links = [{}, {}];
    const card = {querySelector: () => image, querySelectorAll: () => links};
    const document = {
        addEventListener() {},
        createElement: () => card,
    };
    const script = readFileSync(__dirname + "/../dashboard/script.js", "utf8");
    const dashboard = vm.runInNewContext(script + "\nPlaylistDashboard.prototype", {document});
    dashboard.escapeHtml = () => "";
    const title = 'A "quoted" title';
    dashboard.createVideoCard({video_id, title});
    return {image, links, card, title};
}

test("titles and video IDs are assigned as properties outside the HTML template", () => {
    const {image, links, card, title} = render("ab12345_-xy");
    assert.equal(image.alt, title);
    assert.ok(!card.innerHTML.includes(title));
    assert.equal(image.src, "https://img.youtube.com/vi/ab12345_-xy/mqdefault.jpg");
    for (const link of links) assert.equal(link.href, "https://www.youtube.com/watch?v=ab12345_-xy");
});

test("invalid IDs cannot set a thumbnail or navigation target", () => {
    const invalid = 'bad"identifier';
    const {image, links, card} = render(invalid);
    assert.ok(!card.innerHTML.includes(invalid));
    assert.equal(image.src, undefined);
    for (const link of links) assert.equal(link.href, undefined);
});
