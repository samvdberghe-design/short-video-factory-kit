import {loadFont} from '@remotion/fonts';
import {staticFile} from 'remotion';
import {font} from './coverLayouts';

void loadFont({
  family: font,
  url: staticFile('fonts/AlibabaPuHuiTi-3-115-Black.ttf'),
  weight: '900',
});
