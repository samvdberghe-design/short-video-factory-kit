import type {ComponentProps} from 'react';
import {Audio as RemotionAudio, Video as RemotionVideo} from '@remotion/media';
import {useVideoConfig} from 'remotion';
import {EditableText as RemotionText} from './EditableText';

type FrameTiming = {
  from?: number;
  durationInFrames?: number;
  trimBefore?: number;
  trimAfter?: number;
  premountFor?: number;
  postmountFor?: number;
  freeze?: number | null;
};

// Studio writes these values in 30 fps frames. Convert at the component boundary.
function useDeliveryTiming<T extends FrameTiming>(props: T): T {
  const {fps} = useVideoConfig();
  const scale = (value: number | undefined) => value === undefined ? undefined : value * fps / 30;
  return {
    ...props,
    from: scale(props.from),
    durationInFrames: scale(props.durationInFrames),
    trimBefore: scale(props.trimBefore),
    trimAfter: scale(props.trimAfter),
    premountFor: scale(props.premountFor),
    postmountFor: scale(props.postmountFor),
    freeze: props.freeze == null ? props.freeze : scale(props.freeze),
  };
}

export const Video = (props: ComponentProps<typeof RemotionVideo>) =>
  <RemotionVideo {...useDeliveryTiming(props)} />;

export const Audio = (props: ComponentProps<typeof RemotionAudio>) =>
  <RemotionAudio {...useDeliveryTiming(props)} />;

export const EditableText = (props: ComponentProps<typeof RemotionText>) =>
  <RemotionText {...useDeliveryTiming(props)} />;
