/**
 * Inline SVG icon data for the diagram components, copied from Lucide (the
 * icon set the ciaren.com docs diagrams use through lucide-react), so both
 * renderings show the same glyphs without an icon dependency. Each entry is
 * the icon's child elements on Lucide's 24x24, 2px-stroke grid; DiagramIcon
 * supplies the <svg> wrapper.
 *
 * Lucide icons: Copyright (c) Lucide Icons and Contributors, ISC License.
 * Permission to use, copy, modify, and/or distribute this software for any
 * purpose with or without fee is hereby granted, provided that the above
 * copyright notice and this permission notice appear in all copies.
 * https://lucide.dev/license
 */

type IconNode = [tag: string, attrs: Record<string, string>][]

export const ICONS = {
  'arrow-down': [['path', {d: 'M12 5v14'}], ['path', {d: 'm19 12-7 7-7-7'}]],
  'arrow-down-to-line': [['path', {d: 'M12 17V3'}], ['path', {d: 'm6 11 6 6 6-6'}], ['path', {d: 'M19 21H5'}]],
  'arrow-up-from-line': [['path', {d: 'm18 9-6-6-6 6'}], ['path', {d: 'M12 3v14'}], ['path', {d: 'M5 21h14'}]],
  'box': [['path', {d: 'M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z'}], ['path', {d: 'm3.3 7 8.7 5 8.7-5'}], ['path', {d: 'M12 22V12'}]],
  'brain-circuit': [['path', {d: 'M12 13h4'}], ['path', {d: 'M12 18h6a2 2 0 012 2v1'}], ['path', {d: 'M12 8h8'}], ['path', {d: 'M12 9a4.17 4.17 0 01-3 4'}], ['path', {d: 'M16 8V5a2 2 0 012-2'}], ['path', {d: 'M6 18a4 4 0 01-2-7.465'}], ['path', {d: 'M6.004 5.125a4 4 0 00-2.526 5.77'}], ['path', {d: 'M6.294 6.294A3 3 0 1112 5v13a4 4 0 11-7.967-.518'}], ['circle', {cx: '16', cy: '13', r: '0.5', fill: 'currentColor'}], ['circle', {cx: '18', cy: '3', r: '0.5', fill: 'currentColor'}], ['circle', {cx: '20', cy: '21', r: '0.5', fill: 'currentColor'}], ['circle', {cx: '20', cy: '8', r: '0.5', fill: 'currentColor'}]],
  'eraser': [['path', {d: 'M21 21H8a2 2 0 0 1-1.42-.587l-3.994-3.999a2 2 0 0 1 0-2.828l10-10a2 2 0 0 1 2.829 0l5.999 6a2 2 0 0 1 0 2.828L12.834 21'}], ['path', {d: 'm5.082 11.09 8.828 8.828'}]],
  'merge': [['path', {d: 'm8 6 4-4 4 4'}], ['path', {d: 'M12 2v10.3a4 4 0 0 1-1.172 2.872L4 22'}], ['path', {d: 'm20 22-5-5'}]],
  'shield-check': [['path', {d: 'M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z'}], ['path', {d: 'm9 12 2 2 4-4'}]],
  'shuffle': [['path', {d: 'm18 14 4 4-4 4'}], ['path', {d: 'm18 2 4 4-4 4'}], ['path', {d: 'M2 18h1.973a4 4 0 0 0 3.3-1.7l5.454-8.6a4 4 0 0 1 3.3-1.7H22'}], ['path', {d: 'M2 6h1.972a4 4 0 0 1 3.6 2.2'}], ['path', {d: 'M22 18h-6.041a4 4 0 0 1-3.3-1.8l-.359-.45'}]],
  'chart-column': [['path', {d: 'M3 3v16a2 2 0 0 0 2 2h16'}], ['path', {d: 'M18 17V9'}], ['path', {d: 'M13 17V5'}], ['path', {d: 'M8 17v-3'}]],
  'circle-slash': [['circle', {cx: '12', cy: '12', r: '10'}], ['line', {x1: '9', x2: '15', y1: '15', y2: '9'}]],
  'hash': [['line', {x1: '4', x2: '20', y1: '9', y2: '9'}], ['line', {x1: '4', x2: '20', y1: '15', y2: '15'}], ['line', {x1: '10', x2: '8', y1: '3', y2: '21'}], ['line', {x1: '16', x2: '14', y1: '3', y2: '21'}]],
  'rows-3': [['rect', {width: '18', height: '18', x: '3', y: '3', rx: '2'}], ['path', {d: 'M21 9H3'}], ['path', {d: 'M21 15H3'}]],
  'columns-3': [['rect', {width: '18', height: '18', x: '3', y: '3', rx: '2'}], ['path', {d: 'M9 3v18'}], ['path', {d: 'M15 3v18'}]],
  'sigma': [['path', {d: 'M18 7V5a1 1 0 0 0-1-1H6.5a.5.5 0 0 0-.4.8l4.5 6a2 2 0 0 1 0 2.4l-4.5 6a.5.5 0 0 0 .4.8H17a1 1 0 0 0 1-1v-2'}]],
  'type': [['path', {d: 'M12 4v16'}], ['path', {d: 'M4 7V5a1 1 0 0 1 1-1h14a1 1 0 0 1 1 1v2'}], ['path', {d: 'M9 20h6'}]],
  'calendar-clock': [['path', {d: 'M16 14v2.2l1.6 1'}], ['path', {d: 'M16 2v3'}], ['path', {d: 'M21 7.338V5a2 2 0 00-2-2H5a2 2 0 00-2 2v14a2 2 0 002 2h2.338'}], ['path', {d: 'M3 9h5.859'}], ['path', {d: 'M8 2v3'}], ['circle', {cx: '16', cy: '16', r: '6'}]],
  'database': [['ellipse', {cx: '12', cy: '5', rx: '9', ry: '3'}], ['path', {d: 'M3 5V19A9 3 0 0 0 21 19V5'}], ['path', {d: 'M3 12A9 3 0 0 0 21 12'}]],
  'folder': [['path', {d: 'M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z'}]],
  'play': [['path', {d: 'M5 5a2 2 0 0 1 3.008-1.728l11.997 6.998a2 2 0 0 1 .003 3.458l-12 7A2 2 0 0 1 5 19z'}]],
  'workflow': [['rect', {width: '8', height: '8', x: '3', y: '3', rx: '2'}], ['path', {d: 'M7 11v4a2 2 0 0 0 2 2h4'}], ['rect', {width: '8', height: '8', x: '13', y: '13', rx: '2'}]],
  'clock': [['circle', {cx: '12', cy: '12', r: '10'}], ['path', {d: 'M12 6v6l4 2'}]],
  'download': [['path', {d: 'M12 15V3'}], ['path', {d: 'M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4'}], ['path', {d: 'm7 10 5 5 5-5'}]],
  'file-text': [['path', {d: 'M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z'}], ['path', {d: 'M14 2v5a1 1 0 0 0 1 1h5'}], ['path', {d: 'M10 9H8'}], ['path', {d: 'M16 13H8'}], ['path', {d: 'M16 17H8'}]],
  'ban': [['circle', {cx: '12', cy: '12', r: '10'}], ['path', {d: 'M4.929 4.929 19.07 19.071'}]],
  'check': [['path', {d: 'M20 6 9 17l-5-5'}]],
  'hourglass': [['path', {d: 'M5 22h14'}], ['path', {d: 'M5 2h14'}], ['path', {d: 'M17 22v-4.172a2 2 0 0 0-.586-1.414L12 12l-4.414 4.414A2 2 0 0 0 7 17.828V22'}], ['path', {d: 'M7 2v4.172a2 2 0 0 0 .586 1.414L12 12l4.414-4.414A2 2 0 0 0 17 6.172V2'}]],
  'rotate-ccw': [['path', {d: 'M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8'}], ['path', {d: 'M3 3v5h5'}]],
  'x': [['path', {d: 'M18 6 6 18'}], ['path', {d: 'm6 6 12 12'}]],
} satisfies Record<string, IconNode>

export type IconName = keyof typeof ICONS
