"""Thin readers over mature physiological recording libraries."""

def read_edf(path, **kwargs):
    """Read European Data Format/EDF+ through edfio; retain native object."""
    try:
        import edfio
    except ImportError as exc:
        raise ImportError("Install HaRD's [edf] extra for physiological EDF") from exc
    return edfio.read_edf(path, **kwargs)

def edf_grids(path):
    """HARP's native-grid representation, with digital counts and calibration."""
    edf=read_edf(path)
    grids={}
    for signal in edf.signals:
        waves,meta=grids.setdefault(signal.sampling_frequency,({},{}))
        if signal.label in waves:
            raise ValueError(f"Duplicate EDF signal label at one native rate: {signal.label}")
        waves[signal.label]=signal.digital
        gain=(signal.physical_max-signal.physical_min)/(signal.digital_max-signal.digital_min)
        meta[signal.label]=dict(unit=signal.physical_dimension,scale=gain,
            offset=signal.physical_min-signal.digital_min*gain,
            digital_min=signal.digital_min,digital_max=signal.digital_max,
            prefilter=signal.prefiltering,transducer=signal.transducer_type)
    return grids

def read_wfdb(record_name, *, physical=False, smooth_frames=False, **kwargs):
    """Read a WFDB record without implicitly averaging multi-rate frames."""
    try:
        import wfdb
    except ImportError as exc:
        raise ImportError("Install HaRD's [wfdb] extra for WFDB recordings") from exc
    return wfdb.rdrecord(str(record_name),physical=physical,
                         smooth_frames=smooth_frames,**kwargs)
