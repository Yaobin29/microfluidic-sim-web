import { FormEvent, useEffect, useMemo, useState } from "react";

type JobStatus = "queued" | "running" | "succeeded" | "failed" | "dry-run";

type Job = {
  id: string;
  title: string;
  status: JobStatus;
  created_at: string;
  started_at?: string;
  finished_at?: string;
  output_root: string;
  error?: string;
  request: SimulationRequest;
  artifacts?: Record<string, unknown>;
};

type SimulationRequest = {
  title: string;
  water_flow_ul_min: number;
  oil_flows_ul_min: number[];
  end_time_s: number;
  write_interval_s: number;
  target_cell_mm: number;
  run_mode: "openfoam" | "dry-run";
  geometry: {
    depth_mm: number;
    water_reservoir_xmin_mm: number;
    water_reservoir_xmax_mm: number;
    water_reservoir_half_height_mm: number;
    nozzle_half_height_mm: number;
    oil_half_width_mm: number;
    oil_half_height_mm: number;
    outlet_xmax_mm: number;
    outlet_half_height_mm: number;
  };
  material: {
    gelma_wt_percent: number;
    sigma_n_m: number;
    contact_angle_deg: number;
    water_density: number;
    oil_density: number;
    water_kinematic_viscosity: number;
    oil_kinematic_viscosity: number;
  };
  render: {
    aspect_ratio: "16:9" | "4:3";
    fps: number;
    comparison_duration_s: number;
    single_case_duration_s: number;
  };
};

const API = "";

const defaultRequest: SimulationRequest = {
  title: "T-junction GelMA droplet ratio sweep",
  water_flow_ul_min: 20,
  oil_flows_ul_min: [60, 90, 120, 150, 180, 220],
  end_time_s: 0.06,
  write_interval_s: 0.002,
  target_cell_mm: 0.035,
  run_mode: "dry-run",
  geometry: {
    depth_mm: 0.3,
    water_reservoir_xmin_mm: -2.0,
    water_reservoir_xmax_mm: -0.6,
    water_reservoir_half_height_mm: 0.2,
    nozzle_half_height_mm: 0.06,
    oil_half_width_mm: 0.1,
    oil_half_height_mm: 1.2,
    outlet_xmax_mm: 3.0,
    outlet_half_height_mm: 0.15
  },
  material: {
    gelma_wt_percent: 5,
    sigma_n_m: 0.008,
    contact_angle_deg: 110,
    water_density: 1000,
    oil_density: 838,
    water_kinematic_viscosity: 1.0e-5,
    oil_kinematic_viscosity: 3.198090692124105e-5
  },
  render: {
    aspect_ratio: "16:9",
    fps: 24,
    comparison_duration_s: 6,
    single_case_duration_s: 3
  }
};

function fileUrl(job: Job, value: unknown): string | undefined {
  if (typeof value !== "string" || !value) return undefined;
  return `${API}/api/jobs/${job.id}/file?path=${encodeURIComponent(value)}`;
}

function statusLabel(status: JobStatus): string {
  const labels: Record<JobStatus, string> = {
    queued: "排队中",
    running: "运行中",
    succeeded: "已完成",
    failed: "失败",
    "dry-run": "已生成命令"
  };
  return labels[status];
}

function NumericInput({
  label,
  value,
  step,
  onChange
}: {
  label: string;
  value: number;
  step?: string;
  onChange: (value: number) => void;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <input type="number" step={step ?? "0.001"} value={value} onChange={(event) => onChange(Number(event.target.value))} />
    </label>
  );
}

export function App() {
  const [request, setRequest] = useState<SimulationRequest>(defaultRequest);
  const [oilFlowText, setOilFlowText] = useState("60, 90, 120, 150, 180, 220");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const selectedJob = useMemo(() => jobs.find((job) => job.id === selectedJobId) ?? jobs[0], [jobs, selectedJobId]);

  async function refreshJobs() {
    const response = await fetch(`${API}/api/jobs`);
    const data = await response.json();
    setJobs(data.jobs ?? []);
  }

  useEffect(() => {
    refreshJobs().catch(console.error);
    const timer = window.setInterval(() => refreshJobs().catch(console.error), 5000);
    return () => window.clearInterval(timer);
  }, []);

  async function submitJob(event: FormEvent) {
    event.preventDefault();
    setIsSubmitting(true);
    const oilFlows = oilFlowText
      .split(/[,\s]+/)
      .map((item) => Number(item.trim()))
      .filter((value) => Number.isFinite(value) && value > 0);
    try {
      const response = await fetch(`${API}/api/jobs`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...request, oil_flows_ul_min: oilFlows })
      });
      if (!response.ok) {
        throw new Error(await response.text());
      }
      const job = (await response.json()) as Job;
      setSelectedJobId(job.id);
      await refreshJobs();
    } finally {
      setIsSubmitting(false);
    }
  }

  const artifacts = (selectedJob?.artifacts ?? {}) as Record<string, unknown>;
  const previewUrl = selectedJob ? fileUrl(selectedJob, artifacts.preview_png) : undefined;
  const comparisonUrl = selectedJob ? fileUrl(selectedJob, artifacts.comparison_mp4) : undefined;
  const sequenceUrl = selectedJob ? fileUrl(selectedJob, artifacts.single_sequence_mp4) : undefined;
  const reportUrl = selectedJob ? fileUrl(selectedJob, artifacts.report_md) : undefined;

  return (
    <main className="app-shell">
      <section className="hero">
        <div>
          <p className="section-kicker">Microfluidic Simulation Studio</p>
          <h1>把 GelMA 微液滴仿真变成可复现的网站工作流</h1>
          <p className="hero-copy">
            输入油相/水相流速、T-junction 尺寸和物性参数，后端排队运行 OpenFOAM VOF，自动产出 ParaView 可打开文件、分析 JSON、报告和 16:9 视频。
          </p>
        </div>
        <div className="hero-card">
          <strong>当前 MVP</strong>
          <span>本地/服务器运行真实仿真</span>
          <span>GitHub 管理代码与 CI</span>
          <span>浏览器查看视频和结果</span>
        </div>
      </section>

      <section className="workspace">
        <form className="panel form-panel" onSubmit={submitJob}>
          <div className="panel-heading">
            <div>
              <p className="section-kicker">Input</p>
              <h2>仿真参数</h2>
            </div>
            <select
              value={request.run_mode}
              onChange={(event) => setRequest({ ...request, run_mode: event.target.value as SimulationRequest["run_mode"] })}
            >
              <option value="dry-run">Dry run：只生成命令</option>
              <option value="openfoam">OpenFOAM：真实运行</option>
            </select>
          </div>

          <label className="field wide">
            <span>任务名称</span>
            <input value={request.title} onChange={(event) => setRequest({ ...request, title: event.target.value })} />
          </label>

          <div className="grid two">
            <NumericInput label="水相/GelMA flow (uL/min)" value={request.water_flow_ul_min} onChange={(value) => setRequest({ ...request, water_flow_ul_min: value })} />
            <label className="field">
              <span>油相 sweep (uL/min)</span>
              <input value={oilFlowText} onChange={(event) => setOilFlowText(event.target.value)} />
            </label>
            <NumericInput label="终止时间 (s)" value={request.end_time_s} step="0.001" onChange={(value) => setRequest({ ...request, end_time_s: value })} />
            <NumericInput label="输出间隔 (s)" value={request.write_interval_s} step="0.0005" onChange={(value) => setRequest({ ...request, write_interval_s: value })} />
          </div>

          <h3>芯片尺寸 (mm)</h3>
          <div className="grid three">
            <NumericInput label="深度" value={request.geometry.depth_mm} onChange={(value) => setRequest({ ...request, geometry: { ...request.geometry, depth_mm: value } })} />
            <NumericInput label="左水相 reservoir 半高" value={request.geometry.water_reservoir_half_height_mm} onChange={(value) => setRequest({ ...request, geometry: { ...request.geometry, water_reservoir_half_height_mm: value } })} />
            <NumericInput label="nozzle 半高" value={request.geometry.nozzle_half_height_mm} onChange={(value) => setRequest({ ...request, geometry: { ...request.geometry, nozzle_half_height_mm: value } })} />
            <NumericInput label="oil channel 半宽" value={request.geometry.oil_half_width_mm} onChange={(value) => setRequest({ ...request, geometry: { ...request.geometry, oil_half_width_mm: value } })} />
            <NumericInput label="oil channel 半高" value={request.geometry.oil_half_height_mm} onChange={(value) => setRequest({ ...request, geometry: { ...request.geometry, oil_half_height_mm: value } })} />
            <NumericInput label="outlet 半高" value={request.geometry.outlet_half_height_mm} onChange={(value) => setRequest({ ...request, geometry: { ...request.geometry, outlet_half_height_mm: value } })} />
          </div>

          <h3>材料和渲染</h3>
          <div className="grid three">
            <NumericInput label="GelMA (wt%)" value={request.material.gelma_wt_percent} onChange={(value) => setRequest({ ...request, material: { ...request.material, gelma_wt_percent: value } })} />
            <NumericInput label="界面张力 (N/m)" value={request.material.sigma_n_m} step="0.001" onChange={(value) => setRequest({ ...request, material: { ...request.material, sigma_n_m: value } })} />
            <NumericInput label="接触角 (deg)" value={request.material.contact_angle_deg} onChange={(value) => setRequest({ ...request, material: { ...request.material, contact_angle_deg: value } })} />
            <NumericInput label="mesh cell (mm)" value={request.target_cell_mm} step="0.005" onChange={(value) => setRequest({ ...request, target_cell_mm: value })} />
            <NumericInput label="FPS" value={request.render.fps} step="1" onChange={(value) => setRequest({ ...request, render: { ...request.render, fps: value } })} />
            <label className="field">
              <span>视频比例</span>
              <select
                value={request.render.aspect_ratio}
                onChange={(event) => setRequest({ ...request, render: { ...request.render, aspect_ratio: event.target.value as "16:9" | "4:3" } })}
              >
                <option value="16:9">16:9</option>
                <option value="4:3">4:3</option>
              </select>
            </label>
          </div>

          <button className="primary-action" disabled={isSubmitting}>
            {isSubmitting ? "提交中..." : "创建仿真任务"}
          </button>
        </form>

        <section className="panel results-panel">
          <div className="panel-heading">
            <div>
              <p className="section-kicker">Output</p>
              <h2>任务和结果</h2>
            </div>
            <button className="ghost-button" onClick={() => refreshJobs().catch(console.error)}>
              刷新
            </button>
          </div>

          <div className="job-list">
            {jobs.length === 0 ? <p className="muted">还没有任务。可以先用 dry-run 测试 GitHub/Web 闭环。</p> : null}
            {jobs.map((job) => (
              <button key={job.id} className={`job-row ${selectedJob?.id === job.id ? "selected" : ""}`} onClick={() => setSelectedJobId(job.id)}>
                <span>{job.title}</span>
                <strong>{statusLabel(job.status)}</strong>
              </button>
            ))}
          </div>

          {selectedJob ? (
            <div className="result-card">
              <div className="result-meta">
                <span>Job ID: {selectedJob.id}</span>
                <span>Output: {selectedJob.output_root}</span>
              </div>
              {previewUrl ? <img className="preview" src={previewUrl} alt="ratio sweep preview" /> : <div className="empty-preview">等待视频预览生成</div>}
              <div className="artifact-grid">
                {comparisonUrl ? <a href={comparisonUrl}>横向对比 MP4</a> : <span>横向视频未生成</span>}
                {sequenceUrl ? <a href={sequenceUrl}>连续切换 MP4</a> : <span>连续视频未生成</span>}
                {reportUrl ? <a href={reportUrl}>结果报告 Markdown</a> : <span>报告未生成</span>}
              </div>
              {selectedJob.error ? <pre className="error-box">{selectedJob.error}</pre> : null}
            </div>
          ) : null}
        </section>
      </section>
    </main>
  );
}
