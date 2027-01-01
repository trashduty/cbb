const assert = require('node:assert/strict');
const parse = require('../docs/game-time.js');
const dec = '2027-01-01T01:00:00.000Z';
const jan = '2027-01-01T19:00:00.000Z';
for (const now of [Date.parse('2027-01-01T03:31:00Z'), Date.parse('2027-01-01T05:31:00Z')]) {
  assert.equal(parse('Dec 31 08:00PM ET', null, now).toISOString(), dec);
  assert.equal(parse('Jan 01 02:00PM ET', null, now).toISOString(), jan);
  assert(parse('Dec 31 08:00PM ET', null, now).getTime() < now);
  assert(parse('Jan 01 02:00PM ET', null, now).getTime() > now);
  assert.equal(parse('Jan 01 02:00PM ET', '2027-01-02T00:00:30Z', now).toISOString(), '2027-01-02T00:00:30.000Z');
}
assert.equal(parse('Mar 15 06:00PM ET', null, Date.parse('2027-03-14T00:00:00Z')).toISOString(), '2027-03-15T22:00:00.000Z');
assert.equal(parse('invalid', null, Date.now()), null);
console.log('Browser kickoff parser: rollover, exact UTC, DST and invalid-input checks passed.');
