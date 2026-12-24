import {MOVE} from './motion-tokens.js';
// Shared search/music popover motion. Animate the surface, never squeeze its text.
export const GLASS_ENTER=MOVE;
export const GLASS_HIDDEN={opacity:0,y:-10,scale:.965};
export const GLASS_VISIBLE={opacity:1,y:0,scale:1};
