import { registerRoot } from "remotion";
import { RemotionRoot } from "./Root";

registerRoot(RemotionRoot);

import {mountMaterialReview} from "./MaterialReview";
if (typeof document !== "undefined") {mountMaterialReview();}

import {enableChineseStudio} from "./StudioChinese";
if(typeof document!=="undefined"){enableChineseStudio();}

import {enableTimelineSwap} from "./TimelineSwap";
if(typeof document!=="undefined"){enableTimelineSwap();}

import {enableGlobalEditMenu} from "./GlobalEditMenu";
if(typeof document!=="undefined"){enableGlobalEditMenu();}
