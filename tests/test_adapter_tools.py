import gzip
import hashlib
import json
from pathlib import Path
import struct
from types import SimpleNamespace
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import hard_data

def test_scoped_identity_and_source_receipts(tmp_path):
    assert hard_data.stable_id("record","d","v1","source","01")!=hard_data.stable_id("record","d","v2","source","01")
    assert hard_data.stable_id("x",{"a":1,"b":2})==hard_data.stable_id("x",{"b":2,"a":1})
    reg=hard_data.SourceRegistry()
    p=tmp_path/"input.tsv";p.write_text("value\n1\n")
    receipt=hard_data.file_receipt(p,relative_to=tmp_path)
    assert hard_data.verify_file_receipts(tmp_path,[receipt])
    sid=reg.register("dataset_file","input.tsv",access="private",dataset_id="d",revision="r",sha256=receipt["sha256"])
    assert reg.register("dataset_file","input.tsv",access="private",dataset_id="d",revision="r",sha256=receipt["sha256"])==sid
    with pytest.raises(ValueError,match="Conflicting"):
        reg.register("dataset_file","input.tsv",access="public",dataset_id="d",revision="r",sha256=receipt["sha256"])
    assert len(hard_data.table("sources",reg.rows))==1
    p.write_text("value\n2\n")
    with pytest.raises(ValueError,match="checksum"):hard_data.verify_file_receipts(tmp_path,[receipt])

def test_arrow_alignment_and_atomic_batch_write(tmp_path):
    raw=pa.table({"dataset_id":["d"],"name":["Dataset"]})
    aligned=hard_data.align_table("datasets",raw)
    assert aligned.schema.equals(hard_data.SCHEMAS["datasets"])
    assert aligned["description"].null_count==1
    p=tmp_path/"data.parquet"
    receipt=hard_data.write_parquet_batches(p,aligned.to_batches(),aligned.schema)
    assert receipt["rows"]==1
    assert pq.read_table(p).equals(aligned)
    with pytest.raises(FileExistsError):hard_data.write_parquet_batches(p,[],aligned.schema)
    with pytest.raises(ValueError,match="physical type"):
        hard_data.align_table("datasets",pa.table({"dataset_id":pa.array(["d"],type=pa.large_string()),"name":["x"]}))
    with pytest.raises(ValueError,match="declared"):
        hard_data.align_table("datasets",pa.table({"dataset_id":["d"],"name":["x"],"extra":[1]}))

def test_bids_physiology_inheritance_and_events(tmp_path):
    from hard_data.readers.bids import read_physio,inherited_sidecar,matching_events,read_events
    root=tmp_path;folder=root/"sub-01"/"func";folder.mkdir(parents=True)
    (root/"task-rest_physio.json").write_text(json.dumps({"SamplingFrequency":100,"Columns":["resp","pulse"],"StartTime":-1}))
    (folder/"sub-01_task-rest_recording-belt_physio.json").write_text(json.dumps({"StartTime":-2,"resp":{"Units":"V"}}))
    path=folder/"sub-01_task-rest_recording-belt_physio.tsv.gz"
    with gzip.open(path,"wt") as f:f.write("1\t2\n3\tn/a\n")
    data,meta=read_physio(path,root=root)
    assert data.to_pylist()==[{"resp":1.0,"pulse":2.0},{"resp":3.0,"pulse":None}]
    assert meta["StartTime"]==-2 and meta["SamplingFrequency"]==100
    assert len(inherited_sidecar(root,path)[1])==2
    events=folder/"sub-01_task-rest_events.tsv"
    events.write_text("onset\tduration\ttrial_type\n-1\tn/a\tstart\n0\t2\tblock\n")
    assert matching_events(root,path)==events.resolve()
    assert read_events(events)["duration"].to_pylist()==[None,2.0]

def test_eyelink_asc_preserves_native_clock_and_messages():
    from hard_data.readers.eyelink import read_asc
    from io import BytesIO
    source=b"SAMPLES GAZE LEFT RATE 1000\nSTART 100 LEFT\nMSG 101 TRIALID 7\n102 1 2 0\nEFIX L 102 110 8 1 2 3\n103 1\nEND 111\n"
    samples,events,messages,trials,meta=read_asc(BytesIO(source))
    assert samples["timestamp_native"].to_pylist()==[102]
    assert samples["pupil_left"].to_pylist()==[0]
    assert events["event_kind"].to_pylist()==["fixation"]
    assert trials[0]["raw_trial_id"]=="7"
    assert meta["malformed_sample_count"]==1
    assert "MALFORMED_SAMPLE" in messages["record_kind"].to_pylist()

def test_eyelink_converter_receipt_fixture(tmp_path):
    from hard_data.readers.eyelink import convert_edf
    import sys
    # Fake external converter tests only the wrapper contract, not vendor binary parsing.
    exe=tmp_path/"edf2asc";exe.write_text(f"#!{sys.executable}\nimport sys,pathlib\npathlib.Path(sys.argv[-1]).write_bytes(pathlib.Path(sys.argv[-2]).read_bytes())\n")
    exe.chmod(0o755)
    src=tmp_path/"x.edf";src.write_bytes(b"source")
    out=tmp_path/"x.asc"
    r=convert_edf(src,out,executable=str(exe))
    assert r["input_sha256"]==r["output_sha256"] and out.read_bytes()==b"source"

def test_edfio_native_multirate(tmp_path):
    edfio=pytest.importorskip("edfio")
    np=pytest.importorskip("numpy")
    from hard_data.readers.physiology import read_edf,edf_grids
    path=tmp_path/"record.edf"
    edfio.Edf([edfio.EdfSignal(np.array([0.,1.,2.,3.]),2,label="resp",physical_dimension="V"),
              edfio.EdfSignal(np.array([10.,20.]),1,label="pulse",physical_dimension="bpm")]).write(path)
    src=read_edf(path)
    grids=edf_grids(path)
    assert set(grids)=={1,2}
    for signal in src.signals:
        vals,meta=grids[signal.sampling_frequency];m=meta[signal.label]
        np.testing.assert_array_equal(vals[signal.label],signal.digital)
        np.testing.assert_allclose(vals[signal.label]*m["scale"]+m["offset"],signal.data)

def test_wfdb_local_record(tmp_path):
    wfdb=pytest.importorskip("wfdb")
    np=pytest.importorskip("numpy")
    from hard_data.readers.physiology import read_wfdb
    wfdb.wrsamp("record",fs=100,units=["mV"],sig_name=["ECG"],d_signal=np.array([[1],[2],[3]],dtype=np.int64),
                fmt=["16"],adc_gain=[2.0],baseline=[0],write_dir=str(tmp_path))
    rec=read_wfdb(tmp_path/"record",physical=False)
    assert rec.fs==100
    data=rec.e_d_signal[0] if rec.e_d_signal is not None else rec.d_signal[:,0]
    np.testing.assert_array_equal(data,[1,2,3])

def test_labchart_v27_comment_patch():
    pytest.importorskip("adichtion")
    import adichtion.chartdata as cd
    from hard_data.readers.labchart import install_event_manager_patch
    class Cursor:
        def __init__(self,buf):self.buf=buf;self.pos=0;self.texts=["SBA","EBA"]
        def counted(self,_):return self._unpack("<i")[0]
        def _unpack(self,fmt):
            v=struct.unpack_from(fmt,self.buf,self.pos);self.pos+=struct.calcsize(fmt);return v
        def raw(self,n):v=self.buf[self.pos:self.pos+n];self.pos+=n;return v
        def tagged(self,_):return self.texts.pop(0)
    payload=b"".join([struct.pack("<i",1),struct.pack("<iiihh",3,1000,0,0,2),
        struct.pack("<iHH",1,0,0x4000),bytes(range(16)),struct.pack("<ihh",10,-1,250),
        struct.pack("<iHH",1,0,0),struct.pack("<ihh",11,0,750)])
    install_event_manager_patch()
    _,comments=cd._parse_block_list_at(Cursor(payload),SimpleNamespace(index=0,ticks=1000))
    assert [(c.id,c.tick,c.text) for c in comments]==[(10,250,"SBA"),(11,750,"EBA")]

def test_bids_nonstandard_sampling_metadata_not_guessed(tmp_path):
    from hard_data.readers.bids import read_physio
    p=tmp_path/"x_physio.tsv"
    p.write_text("1\n")
    p.with_suffix(".json").write_text(json.dumps({"Columns":["x"],"SamplingFrequency":"1000 Hz","StartTime":0}))
    with pytest.raises(ValueError,match="Invalid BIDS"):
        read_physio(p)

def test_exact_source_registry_both_locators():
    reg=hard_data.SourceRegistry()
    row=dict(source_id="paper",source_type="paper",access="private",
        url="https://example.org/paper",local_ref="papers/paper.pdf")
    assert reg.add(row)=="paper"
    assert reg.add(row)=="paper"
    assert reg.rows[0]["local_ref"]=="papers/paper.pdf"
    assert reg.rows[0]["url"]=="https://example.org/paper"
    assert reg.add(dict(source_id="unlocated",source_type="paper",access="private"))=="unlocated"

def test_eyelink_directory_mode_fixture(tmp_path):
    from hard_data.readers.eyelink import convert_edf
    import sys
    exe=tmp_path/"edf2asc";exe.write_text(f"#!{sys.executable}\nimport sys,pathlib\np=pathlib.Path(sys.argv[-1]);(pathlib.Path(sys.argv[-2])/p.with_suffix('.asc').name).write_bytes(p.read_bytes())\n")
    exe.chmod(0o755)
    src=tmp_path/"x.edf";src.write_bytes(b"source")
    out=tmp_path/"chosen.asc"
    r=convert_edf(src,out,executable=str(exe),output_directory=True)
    assert r["output_directory"] and out.read_bytes()==b"source"
