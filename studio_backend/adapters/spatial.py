"""Deterministic stereo positioning for a mono point-source sound cue."""


def spatial_filter(spatial, length):
    """Linear pan/distance trajectories in cue-local time, not HRTF or Doppler."""
    if not 0 < length < float("inf"):
        raise ValueError("Spatial cue needs a finite positive duration")
    end_pan = spatial.pan_start if spatial.pan_end is None else spatial.pan_end
    end_distance = spatial.distance_start_m if spatial.distance_end_m is None else spatial.distance_end_m
    progress = f"min(1,max(0,t/{length:.12g}))"
    pan = f"({spatial.pan_start}+({end_pan-spatial.pan_start})*{progress})"
    distance = f"({spatial.distance_start_m}+({end_distance-spatial.distance_start_m})*{progress})"
    gain = f"1/max(1,{distance})"
    angle = f"PI/4*(1+{pan})"
    return ("aformat=channel_layouts=mono,"
            f"aeval=exprs='val(0)*({gain})*cos({angle})|val(0)*({gain})*sin({angle})':channel_layout=stereo")
