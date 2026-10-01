import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
const helper = readFileSync(new URL('../src/lib/escapeHTML.js', import.meta.url), 'utf8');
const { escapeHTML } = await import('data:text/javascript,' + encodeURIComponent(helper));
test('API/AI text cannot add elements or event handlers to feedback markup', () => {
  for (const text of ['<img src=x onerror="alert(1)">', '</div><svg onload=alert(1)>', '<script>alert(1)</script>']) {
    const escaped = escapeHTML(text);
    assert.ok(!escaped.includes('<'));
    assert.ok(!escaped.includes('>'));
    assert.ok(!escaped.includes('"'));
  }
});
test('Spanish letters survive escaping and existing entities cannot bypass it', () => {
  assert.equal(escapeHTML('niño, canción, ¿qué?'), 'niño, canción, ¿qué?');
  assert.equal(escapeHTML('&lt;img&gt;'), '&amp;lt;img&amp;gt;');
  assert.equal(escapeHTML(null), '');
});
