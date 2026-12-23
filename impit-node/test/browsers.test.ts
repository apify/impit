import { test, expect } from 'vitest';

import { Impit, Browser, listBrowsers } from '../index.wrapper.js';

const ALIASES = ['chrome', 'firefox', 'okhttp'];
// napi-rs defines the members of `Browser` as non-enumerable.
const BROWSERS = Object.getOwnPropertyNames(Browser).map((key) => Browser[key as keyof typeof Browser]);

test('the Browser enum is listBrowsers() and the aliases', () => {
    const names = listBrowsers().map((info) => info.name);
    expect(new Set(names).size).toBe(names.length);
    expect(new Set(BROWSERS)).toEqual(new Set([...names, ...ALIASES]));
});

test('listBrowsers() describes each browser', () => {
    for (const info of listBrowsers()) {
        expect(Object.keys(info).sort()).toEqual(['browser', 'name', 'os', 'version']);
        expect(['Chrome', 'Firefox', 'Safari', 'OkHttp']).toContain(info.browser);
        expect(['Windows', 'macOS', 'Linux', 'iOS', 'Android']).toContain(info.os);
        expect(info.version).not.toBe('');
    }
});

test.each(BROWSERS)('%s is accepted', (browser) => {
    expect(() => new Impit({ browser })).not.toThrow();
});
