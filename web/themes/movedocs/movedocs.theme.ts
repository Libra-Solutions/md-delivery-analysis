// The movedocs theme. `astryx experimental theme editor` wrote this file once and never changes it again.
// The checked settings live in movedocs.settings.json and the generated movedocs.settings.ts;
// change them with `astryx experimental theme editor set movedocs ...`. Add your own changes below: they win over the settings.
import {defineTheme} from '@astryxdesign/core/theme';
import {movedocsSettings} from './movedocs.settings';

export const movedocsTheme = defineTheme({
  extends: movedocsSettings,
  name: 'movedocs',
});
