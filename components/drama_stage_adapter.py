# ==============================================================
# 漫剧生产六阶段编排适配器 v1.1（闭环审核补全件 + H3 跨仓对接）
# 定位：将 ReAct-C 九步闭环引擎适配到 YYC3-03 漫剧六大生产阶段，
#       补齐「九步闭环（通用协同）↔ 六阶段（漫剧生产）」的落地断点
# v1.1 变更（2026-09-26）：DramaToolGateway.image_to_video 由 stub 替换为经
#       YYC3-MiniMax-H3 agent 网关真实调用（HA：未配置/不可达自动回落 stub，
#       本地调试链路永不断流）；新增 H3VisionClient（仅标准库，零新依赖）
# v1.3 变更（2026-10-02）：IPAdapter 身份锚定双档位接线（HANDOFF 37 轮用户决策）——
#       默认 plus_face 档不变（PLUS FACE w0.15 + LoRA v2 组合，mean 0.8672 达标
#       生产锚定）；新增 faceid 档（IPAdapterFaceID PlusV2，min 0.8036 全实验
#       冠军，防最差帧场景），经 ipa_profile 参数或 COMFYUI_IPA_PROFILE 环境变量
#       切换，缺省行为零变更（评测先行纪律：离线 4 种子留证达标后方接线）
# v1.4 变更（2026-10-05）：SDXL 基模迁移阶段 3 接线（G4 §三十一/三十二）——新增
#       instantid 档（DreamShaperXL_Lightning + sd-hero-xl LoRA + InstantID 三件套，
#       冠军配置 lora_strength 0.6 × iid 0.6；离线 mean 0.9324/min 0.9265 + 生产域
#       复验 mean 0.9349 全镜 ≥0.85 达标，SD15 生产域 100% 拒绝率问题终结）；
#       采样随档切换 Lightning 蒸馏档（steps8/cfg1.8/sgm_uniform）；新增
#       lora_strength 参数（默认 1.0 历史口径零变更）；plus_face/faceid 缺省
#       行为零变更（评测先行纪律：生产域复验达标后方接线）
# 对齐文档：
#   - docs/YYC3-03-AI漫剧智能体编排方案.md §2.3（漫剧×ReAct-C 九步映射）
#   - docs/YYC3-AI-Family-Comic-Drama-Agent/YYC3-AI-Family-Agent-全量闭环架构总纲.md §6
#   - docs/YYC3-AI-Family-Comic-Drama-完整版文件树.md（仓库三 conductor/workflows）
# 行业对标（2026-09 调研）：
#   - AniME（Bilibili, SIGGRAPH Asia 2025）：Director Agent 全局记忆 + MCP 工具集
#   - ArcReel：子 Agent 大上下文内部消化、只回传摘要（防上下文爆炸）
#   - 纳米漫剧流水线（360）：单向车道→可回退多车道；资产先行锁定一致性
# 依赖：与 ai_family_orchestrator.py 同目录；无新增第三方依赖
# ==============================================================
import time
from enum import Enum
from urllib.parse import urlparse

import hashlib
import hmac
import ipaddress
import os
import socket

from ai_family_orchestrator import AIFamilyOrchestrator


# -------------------------- 阶段与状态定义 --------------------------
class Stage(str, Enum):
    """漫剧生产六大阶段（对齐 YYC3-03 §2.2）"""
    CREATIVE_KICKOFF = "01_creative_kickoff"      # 阶段1 创意立项
    SCRIPT_STORYBOARD = "02_script_storyboard"    # 阶段2 剧本分镜
    PRODUCTION_DISPATCH = "03_production_dispatch" # 阶段3 生产调度
    AUDIOVISUAL_GEN = "04_audiovisual_gen"        # 阶段4 视听生成
    COMPOSE_DELIVER = "05_compose_deliver"        # 阶段5 合成交付
    OPS_FEEDBACK = "06_ops_feedback"              # 阶段6 运营闭环


class StageStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PASSED = "passed"        # 质检/审计通过
    REWORK = "rework"        # 打回重做（质量闭环）
    BLOCKED = "blocked"      # 安全拦截（合规红线）


# 阶段→ReAct-C 步骤+场景分支映射（对齐 YYC3-03 §2.3 / 总纲 §6）
STAGE_SCENE_MAP = {
    Stage.CREATIVE_KICKOFF:      {"scene": "C", "steps": "Step1/2/3 + brainstorm"},
    Stage.SCRIPT_STORYBOARD:     {"scene": "B", "steps": "Step3/4（语枢·剧本分镜）"},
    Stage.PRODUCTION_DISPATCH:   {"scene": "A", "steps": "Step2/6 + plan_tasks"},
    Stage.AUDIOVISUAL_GEN:       {"scene": "F", "steps": "Step5 + Step7 质检重绘闭环"},
    Stage.COMPOSE_DELIVER:       {"scene": "A", "steps": "Step6 + Step8 审计交付"},
    Stage.OPS_FEEDBACK:          {"scene": "F", "steps": "Step4（预见）+ Step9 产能画像"},
}

# 阶段→主责 Agent（对齐 YYC3-03 §2.1 漫剧专属角色）
STAGE_OWNERS = {
    Stage.CREATIVE_KICKOFF:      ["创想·灵韵", "格物·宗师", "元启·天枢"],
    Stage.SCRIPT_STORYBOARD:     ["语枢·万物", "智云·守护"],
    Stage.PRODUCTION_DISPATCH:   ["元启·天枢", "言启·千行"],
    Stage.AUDIOVISUAL_GEN:       ["创想·灵韵", "智云·守护"],
    Stage.COMPOSE_DELIVER:       ["元启·天枢", "创想·灵韵"],
    Stage.OPS_FEEDBACK:          ["预见·先知", "知遇·伯乐"],
}

# NAS 标准落位（对齐完整版文件树 projects/{project_id}/）
PROJECT_SUBDIRS = ("script", "storyboard", "images", "clips", "audio", "state", "output")


class H3VisionClient:
    """H3 视听生成网关客户端 v1.0（对接 YYC3-MiniMax-H3 agent/h3_agent/gateway.py）

    - 端点：POST {H3_AGENT_GATEWAY}/api/tasks（task_type=generate_single，同步回执；
      批次闭环走 /api/stages/audiovisual，产物经 H3 manifest / NAS batches.json 查询）
    - 鉴权：X-Claim-Token——HMAC-SHA256 签名算法与 H3 侧 security.issue_claim 完全一致；
      共享密钥 AGENT_CLAIM_SECRET（发放自 H3 仓库 .secrets/agent_claim.env，勿入库）
    - 高可用：网关未配置或调用失败 → 调用方回落 stub（status=stub_fallback），永不断流
    - 依赖：仅标准库（urllib/hashlib/hmac），零新增第三方
    """

    def __init__(self):
        self.base = os.getenv("H3_AGENT_GATEWAY", "").rstrip("/")
        self.secret = os.getenv("AGENT_CLAIM_SECRET", "")
        self.timeout = int(os.getenv("H3_GATEWAY_TIMEOUT", "30"))
        self._validate_base()

    def _validate_base(self):
        """SSRF 防护三道闸：①仅 http(s)；②主机白名单（默认仅本机回环）；③解析 IP 边界校验。

        白名单默认只含本机回环（H3 网关为本机基础设施）；指向内网其他主机必须
        显式配置 H3_ALLOWED_HOSTS。每次校验都重新解析 DNS（防 rebinding），并
        无条件拒绝链路本地/组播/保留地址。
        """
        if not self.base:
            return
        u = urlparse(self.base)
        host = (u.hostname or "").lower()
        explicit = {h.strip().lower() for h in os.getenv(
            "H3_ALLOWED_HOSTS", "localhost,127.0.0.1,::1").split(",") if h.strip()}
        if u.scheme not in ("http", "https") or not host:
            raise PermissionError(f"H3_AGENT_GATEWAY 非法 URL（须为 http/https）: {self.base}")
        if host not in explicit:
            raise PermissionError(
                f"H3_AGENT_GATEWAY 主机不在白名单（SSRF 防护）: {host}；"
                f"如需内网地址请显式配置 H3_ALLOWED_HOSTS")
        self._allowed_hosts = explicit
        for sa in {info[4][0] for info in socket.getaddrinfo(host, None)}:
            ip = ipaddress.ip_address(sa)
            if ip.is_loopback:
                continue  # 本机回环：白名单默认目标（H3 网关为本机基础设施）
            if ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
                # 注意：Python 3.13+ 将 ::1 归入保留段的判定不用于回环放行，
                # 回环已在上方显式放行；此处拦截链路本地（含云元数据 169.254）等
                raise PermissionError(f"SSRF 防护：解析地址 {ip} 不可用（链路本地/组播/保留段）")

    def _call(self, path: str, body: bytes | None = None,
              headers: dict | None = None) -> bytes:
        """唯一网络出口（SSRF 收敛点）：白名单复验 → Request → urlopen。

        每次调用都强制重跑 _validate_base 并断言主机在白名单内，
        防止运行期环境变量被篡改后绕过初始化校验。
        """
        import urllib.request as _rq
        if not self.enabled:
            raise RuntimeError("H3_AGENT_GATEWAY 未配置")
        self._validate_base()
        u = urlparse(self.base)
        host = (u.hostname or "").lower()
        assert host in self._allowed_hosts, f"SSRF 防护：主机不在白名单 {host}"
        url = f"{self.base}{path}"
        req = _rq.Request(url, data=body, headers=headers or {})
        with _rq.urlopen(req, timeout=self.timeout) as resp:
            return resp.read()

    @property
    def enabled(self) -> bool:
        return bool(self.base)

    def _claim(self, trace_id: str, task_type: str) -> str:
        """签发 X-Claim-Token（与 H3 issue_claim 同构：trace|task|issued_at|ttl）"""
        import json as _json
        if not self.secret:
            raise PermissionError("AGENT_CLAIM_SECRET 未配置，无法签发 claim")
        issued_at = int(time.time())
        ttl = int(os.getenv("H3_CLAIM_TTL", "300"))
        payload = f"{trace_id}|{task_type}|{issued_at}|{ttl}"
        sig = hmac.new(self.secret.encode(), payload.encode(),
                       hashlib.sha256).hexdigest()
        return _json.dumps({"trace_id": trace_id, "task_type": task_type,
                            "issued_at": issued_at, "ttl": ttl,
                            "signature": sig})

    def healthz(self) -> dict:
        """网关健康探测（传输模式 / claim 就绪状态）"""
        import json as _json
        return _json.loads(self._call("/api/healthz").decode())

    def generate_single(self, batch: str, seeds: str = "42",
                        prompt_file: str = "", variant: str = "",
                        preview: bool = False) -> dict:
        """阶段4 任务式单条 → POST /api/tasks（不改 H3 源文件，seeds 白名单仅数字）"""
        import json as _json
        import uuid as _uuid
        if not self.enabled:
            raise RuntimeError("H3_AGENT_GATEWAY 未配置")
        trace_id = f"trace-{time.strftime('%Y%m%d')}-{_uuid.uuid4().hex[:8]}"
        payload: dict = {"batch": str(batch), "seeds": str(seeds)}
        if prompt_file:
            payload["prompt_file"] = prompt_file
        if variant in ("nf4", "pruned"):
            payload["variant"] = variant
        if preview:
            payload["preview"] = True
        body = _json.dumps({"task_type": "generate_single",
                            "payload": payload}).encode()
        resp = self._call(
            "/api/tasks", body=body,
            headers={"Content-Type": "application/json",
                     "X-Claim-Token": self._claim(trace_id, "generate_single")})
        return _json.loads(resp.decode())


class ComfyUIClient:
    """ComfyUI 文生图客户端 v1.0（M3 视听产能 · DramaToolGateway 桩→实）

    - 端点：POST {COMFYUI_URL}/prompt（API 工作流）→ 轮询 /history/{prompt_id}
      → GET /view 拉取产物图
    - 工作流：标准 SD API 格式最小图（Loader→CLIP×2→KSampler→VAEDecode→Save），
      模型名经 COMFYUI_MODEL 配置（默认 SDXL base）
    - 高可用：未配置/不可达/超时 → 调用方回落 stub（status=stub_fallback）
    - SSRF 防护三道闸与 H3VisionClient 同构（协议/主机白名单/解析 IP 边界）
    - 依赖：仅标准库（urllib/json/time/uuid）
    """

    def __init__(self):
        self.base = os.getenv("COMFYUI_URL", "").rstrip("/")
        self.model = os.getenv("COMFYUI_MODEL", "sd_xl_base_1.0.safetensors")
        self.timeout = int(os.getenv("COMFYUI_TIMEOUT", "300"))
        self.poll_interval = float(os.getenv("COMFYUI_POLL_INTERVAL", "1.0"))
        # IPAdapter 身份锚定档位（plus_face=生产默认；faceid=FaceID PlusV2 备选）
        self.ipa_profile = os.getenv("COMFYUI_IPA_PROFILE", "plus_face")
        self._allowed_hosts = set()
        self._validate_base()

    @property
    def enabled(self) -> bool:
        return bool(self.base)

    def _validate_base(self):
        """SSRF 防护：仅 http(s) + 主机白名单（默认本机回环）+ 解析 IP 边界"""
        if not self.base:
            return
        u = urlparse(self.base)
        host = (u.hostname or "").lower()
        explicit = {h.strip().lower() for h in os.getenv(
            "COMFY_ALLOWED_HOSTS", "localhost,127.0.0.1,::1").split(",") if h.strip()}
        if u.scheme not in ("http", "https") or not host:
            raise PermissionError(f"COMFYUI_URL 非法 URL（须为 http/https）: {self.base}")
        if host not in explicit:
            raise PermissionError(
                f"COMFYUI_URL 主机不在白名单（SSRF 防护）: {host}；"
                f"如需内网地址请显式配置 COMFY_ALLOWED_HOSTS")
        self._allowed_hosts = explicit
        for sa in {info[4][0] for info in socket.getaddrinfo(host, None)}:
            ip = ipaddress.ip_address(sa)
            if ip.is_loopback:
                continue
            if ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
                raise PermissionError(f"SSRF 防护：解析地址 {ip} 不可用（链路本地/组播/保留段）")

    def _workflow(self, prompt: str, negative: str, width: int = 1024,
                  height: int = 1024, seed: int | None = None,
                  ref_image: str | None = None, lora: str | None = None,
                  ipa_weight: float = 0.85, ipa_profile: str = "plus_face",
                  ipa_faceidv2: float = 3.0,
                  lora_strength: float = 1.0) -> dict:
        """标准 SD API 最小工作流（真实 ComfyUI 可直接执行）

        :param ref_image: IPAdapter 参考图文件名（须位于 ComfyUI/input/）；
                          提供时启用身份锚定（档位由 ipa_profile 决定）
        :param lora: LoRA 文件名（ComfyUI/models/loras/ 内；提供时插入 LoraLoader，
                     model/clip 全链注入——M3 二轮 combo 实证 w=0.15 最优）
        :param ipa_weight: IPAdapter 权重（默认 0.85 历史口径；combo 实证 0.85 为
                           负交互区，LoRA 组合时生产口径取 0.15；faceid 档评测
                           冠军配置同为 0.15；instantid 档冠军配置 0.6）
        :param ipa_profile: 身份锚定档位——
                            "plus_face"：PLUS FACE 预设（生产默认，mean 口径锚定）；
                            "faceid"：FaceID PlusV2（min 0.8036 防最差帧备选，
                            须 ip-adapter-faceid-plusv2_sd15.bin + 配套 lora 已落
                            models/ipadapter 与 models/loras）；
                            "instantid"：SDXL InstantID 档（v1.4，阶段 3 接线：
                            DreamShaperXL_Lightning + sd-hero-xl LoRA + InstantID，
                            生产域复验 mean 0.9349 全镜 ≥0.85 达标，G4-20261005
                            留证；须 DSXL ckpt + models/instantid/ip-adapter.bin +
                            controlnet/instantid/ + insightface antelopev2 已落位）
        :param ipa_faceidv2: faceid 档 weight_faceidv2（评测冠军配置 fv3.0）
        :param lora_strength: LoRA 强度（默认 1.0 历史口径零变更；instantid 档
                            冠军配置 0.6——G4 §三十一 网格峰值 lora0.6×iid0.6）
        """
        sampler = {"class_type": "KSampler", "inputs": {
            "seed": seed if seed is not None else int(time.time()) % (2 ** 31),
            "steps": 25, "cfg": 7.0,
            "sampler_name": "euler", "scheduler": "normal", "denoise": 1.0,
            "model": ["4", 0], "positive": ["6", 0],
            "negative": ["7", 0], "latent_image": ["5", 0]}}
        if ipa_profile == "instantid":
            # Lightning 蒸馏档采样（instantid 档内在要求：25步/cfg7 会过曝；
            # 与阶段 1/2/3 评测同参，评测先行纪律锚定）
            sampler["inputs"].update(steps=8, cfg=1.8, scheduler="sgm_uniform")
        wf = {
            "3": sampler,
            "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": self.model}},
            "5": {"class_type": "EmptyLatentImage", "inputs": {
                "width": width, "height": height, "batch_size": 1}},
            "6": {"class_type": "CLIPTextEncode", "inputs": {
                "text": prompt, "clip": ["4", 1]}},
            "7": {"class_type": "CLIPTextEncode", "inputs": {
                "text": negative or "低质量、变形、多余手指、水印", "clip": ["4", 1]}},
            "8": {"class_type": "VAEDecode", "inputs": {
                "samples": ["3", 0], "vae": ["4", 2]}},
            "9": {"class_type": "SaveImage", "inputs": {
                "images": ["8", 0], "filename_prefix": "yyc3/shot"}},
        }
        if lora:
            # LoRA 全链注入（KSampler 与 CLIP 编码均生效；combo 生产配置第一杠杆）
            wf["13"] = {"class_type": "LoraLoader", "inputs": {
                "lora_name": lora, "strength_model": lora_strength,
                "strength_clip": lora_strength,
                "model": ["4", 0], "clip": ["4", 1]}}
            wf["6"]["inputs"]["clip"] = ["13", 1]
            wf["7"]["inputs"]["clip"] = ["13", 1]
            sampler["inputs"]["model"] = ["13", 0]
        if ref_image:
            if ipa_profile == "instantid":
                # InstantID 档（v1.4，SDXL 生产域达标）：三件套装载
                # （ip-adapter.bin / instantid controlnet / antelopev2），
                # 工作流与 run_sdxl_combo_sweep 冠军档逐参一致（评测同构性最强证明）
                wf["31"] = {"class_type": "InstantIDModelLoader",
                            "inputs": {"instantid_file": "ip-adapter.bin"}}
                wf["38"] = {"class_type": "InstantIDFaceAnalysis",
                            "inputs": {"provider": "CPU"}}
                wf["16"] = {"class_type": "ControlNetLoader",
                            "inputs": {"control_net_name":
                                       "instantid/controlnet.safetensors"}}
                wf["11"] = {"class_type": "LoadImage", "inputs": {"image": ref_image}}
                wf["60"] = {"class_type": "ApplyInstantID", "inputs": {
                    "instantid": ["31", 0], "insightface": ["38", 0],
                    "control_net": ["16", 0], "image": ["11", 0],
                    "model": sampler["inputs"]["model"],
                    "positive": ["6", 0], "negative": ["7", 0],
                    "weight": ipa_weight, "start_at": 0.0, "end_at": 1.0}}
                sampler["inputs"]["model"] = ["60", 0]
                sampler["inputs"]["positive"] = ["60", 1]
                sampler["inputs"]["negative"] = ["60", 2]
            else:
                ipa_model_src = ["13", 0] if lora else ["4", 0]
                if ipa_profile == "faceid":
                    # FaceID PlusV2 档（min 稳定度备选）：统一装载器自动装配配套
                    # lora（lora_strength 0.6），IPAdapterFaceID 逐参与离线评测
                    # 冠军配置一致（w0.15/fv3.0/linear/concat/V only，G4-20261002）
                    wf["10"] = {"class_type": "IPAdapterUnifiedLoaderFaceID",
                                "inputs": {"model": ipa_model_src,
                                           "preset": "FACEID PLUS V2",
                                           "lora_strength": 0.6, "provider": "CPU"}}
                    wf["11"] = {"class_type": "LoadImage",
                                "inputs": {"image": ref_image}}
                    wf["12"] = {"class_type": "IPAdapterFaceID", "inputs": {
                        "model": ["10", 0], "ipadapter": ["10", 1],
                        "image": ["11", 0],
                        "weight": ipa_weight, "weight_faceidv2": ipa_faceidv2,
                        "weight_type": "linear", "combine_embeds": "concat",
                        "start_at": 0.0, "end_at": 1.0, "embeds_scaling": "V only"}}
                else:
                    # PLUS FACE 档（生产默认）：脸区域身份嵌入，mean 口径达标锚定
                    wf["10"] = {"class_type": "IPAdapterUnifiedLoader", "inputs": {
                        "model": ipa_model_src, "preset": "PLUS FACE (portraits)"}}
                    wf["11"] = {"class_type": "LoadImage",
                                "inputs": {"image": ref_image}}
                    wf["12"] = {"class_type": "IPAdapter", "inputs": {
                        "model": ["10", 0], "ipadapter": ["10", 1],
                        "image": ["11", 0],
                        "weight": ipa_weight, "start_at": 0.0, "end_at": 0.9,
                        "weight_type": "standard"}}
                wf["3"]["inputs"]["model"] = ["12", 0]
        return wf

    def generate_image(self, prompt: str, out_path: str,
                       negative: str = "", width: int = 1024, height: int = 1024,
                       seed: int | None = None, ref_image: str | None = None,
                       lora: str | None = None, ipa_weight: float = 0.85,
                       ipa_profile: str | None = None,
                       ipa_faceidv2: float = 3.0,
                       lora_strength: float = 1.0) -> dict:
        """提交文生图任务并轮询取回产物（bytes 落 out_path）

        :param seed: 固定种子（身份锁定重生成用）；缺省按时间随机
        :param ref_image: IPAdapter 参考图文件名（ComfyUI/input/ 内；身份锚定）
        :param lora: LoRA 文件名（ComfyUI/models/loras/ 内；combo 生产配置）
        :param ipa_weight: IPAdapter 权重（combo 实证 LoRA 组合时 0.15 最优；
                           instantid 档冠军配置 0.6）
        :param ipa_profile: 身份锚定档位（plus_face/faceid/instantid）；缺省读
                            COMFYUI_IPA_PROFILE 环境变量，再缺省 plus_face
        :param ipa_faceidv2: faceid 档 weight_faceidv2（评测冠军配置 fv3.0）
        :param lora_strength: LoRA 强度（默认 1.0 历史口径零变更；
                              instantid 档冠军配置 0.6）
        """
        import json as _json
        import urllib.parse as _parse
        import urllib.request as _rq
        import uuid as _uuid
        if not self.enabled:
            raise RuntimeError("COMFYUI_URL 未配置")
        self._validate_base()
        u = urlparse(self.base)
        assert (u.hostname or "").lower() in self._allowed_hosts, "SSRF 防护：主机不在白名单"

        client_id = _uuid.uuid4().hex
        body = _json.dumps({"prompt": self._workflow(
            prompt, negative, width, height, seed, ref_image, lora,
            ipa_weight, ipa_profile or self.ipa_profile, ipa_faceidv2,
            lora_strength),
            "client_id": client_id}).encode()
        req = _rq.Request(f"{self.base}/prompt", data=body,
                          headers={"Content-Type": "application/json"})
        with _rq.urlopen(req, timeout=30) as resp:
            submit = _json.loads(resp.read().decode())
        prompt_id = submit["prompt_id"]

        deadline = time.time() + self.timeout
        while time.time() < deadline:
            with _rq.urlopen(f"{self.base}/history/{prompt_id}", timeout=30) as resp:
                history = _json.loads(resp.read().decode())
            entry = history.get(prompt_id)
            if entry and entry.get("status", {}).get("completed", False):
                for _node, out in (entry.get("outputs") or {}).items():
                    for img in out.get("images", []):
                        q = _parse.urlencode({"filename": img["filename"],
                                              "subfolder": img.get("subfolder", ""),
                                              "type": img.get("type", "output")})
                        with _rq.urlopen(f"{self.base}/view?{q}", timeout=60) as r:
                            data = r.read()
                        from pathlib import Path as _P
                        _P(out_path).write_bytes(data)
                        return {"status": "ok", "prompt_id": prompt_id,
                                "image_path": str(out_path), "bytes": len(data)}
            time.sleep(self.poll_interval)
        raise TimeoutError(f"ComfyUI 任务 {prompt_id} 超时（{self.timeout}s）")


class TTSClient:
    """TTS 客户端 v1.0（OpenAI 兼容 /v1/audio/speech；M4 配音链）

    - 端点：POST {TTS_API_URL}/v1/audio/speech（body: model/input/voice，响应=音频 bytes）
    - 后端形态：独立 TTS 服务进程（本地 piper / 云端兼容端点均可）
    - 高可用：未配置/失败 → 调用方回落 stub（永不断流）
    - SSRF：沿用主机白名单三道闸模式（TTS_ALLOWED_HOSTS）
    """

    def __init__(self):
        self.base = os.getenv("TTS_API_URL", "").rstrip("/")
        self.model = os.getenv("TTS_MODEL", "piper-zh")
        self.voice = os.getenv("TTS_VOICE", "zh_CN-huayan-medium")
        self.timeout = int(os.getenv("TTS_TIMEOUT", "120"))
        self._allowed_hosts = set()
        self._validate_base()

    @property
    def enabled(self) -> bool:
        return bool(self.base)

    def _validate_base(self):
        if not self.base:
            return
        u = urlparse(self.base)
        host = (u.hostname or "").lower()
        explicit = {h.strip().lower() for h in os.getenv(
            "TTS_ALLOWED_HOSTS", "localhost,127.0.0.1,::1").split(",") if h.strip()}
        if u.scheme not in ("http", "https") or not host:
            raise PermissionError(f"TTS_API_URL 非法 URL: {self.base}")
        if host not in explicit:
            raise PermissionError(f"TTS_API_URL 主机不在白名单: {host}")
        self._allowed_hosts = explicit
        for sa in {info[4][0] for info in socket.getaddrinfo(host, None)}:
            ip = ipaddress.ip_address(sa)
            if ip.is_loopback:
                continue
            if ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
                raise PermissionError(f"SSRF 防护：TTS 解析地址 {ip} 不可用")

    def synthesize(self, text: str, out_path: str) -> dict:
        """合成语音并落盘（bytes → out_path.wav）"""
        import json as _json
        import urllib.request as _rq
        if not self.enabled:
            raise RuntimeError("TTS_API_URL 未配置")
        self._validate_base()
        u = urlparse(self.base)
        assert (u.hostname or "").lower() in self._allowed_hosts, "TTS 主机不在白名单"
        body = _json.dumps({"model": self.model, "input": text,
                            "voice": self.voice,
                            "response_format": "wav"}).encode()
        req = _rq.Request(f"{self.base}/v1/audio/speech", data=body,
                          headers={"Content-Type": "application/json"})
        with _rq.urlopen(req, timeout=self.timeout) as r:
            data = r.read()
        from pathlib import Path as _P
        _P(out_path).write_bytes(data)
        return {"status": "ok", "audio_path": str(out_path), "bytes": len(data)}


class DramaToolGateway:
    """漫剧工具网关（v1.2：text_to_image 已对接 ComfyUI；image_to_video 已对接 H3）

    生产环境经 0379-World 网关 /v1/mcp 代理调用（统一鉴权审计）；
    文生图走 ComfyUI（COMFYUI_URL）；图生视频走 H3 agent 网关（H3_AGENT_GATEWAY）；
    tts/sync_score/compose 仍为接口桩（M3 后续接入，签名不变）。
    未配置/不可达一律回落 stub（本地调试链路永不断流，五高-高可用）。
    对标：AniME「每个 Specialist Agent 绑定专属 MCP 工具集」模式。
    """

    def __init__(self):
        self.h3 = H3VisionClient()
        self.comfy = ComfyUIClient()
        self.tts_client = TTSClient()

    def tts(self, text: str, voice_id: str = "default",
            out_path: str | None = None) -> dict:
        """TTS 配音（M4；独立 TTS 服务 OpenAI 兼容端点，未配置回落 stub）"""
        base = {"task_type": "tts", "chars": len(text), "voice_id": voice_id}
        if self.tts_client.enabled:
            try:
                if not out_path:
                    out_path = f"/tmp/yyc3_tts_{int(time.time() * 1000)}.wav"
                result = self.tts_client.synthesize(text, out_path)
                result.update(base)
                return result
            except Exception as e:  # noqa: BLE001
                base["status"] = "stub_fallback"
                base["error"] = str(e)[:120]
                return base
        base["status"] = "stub"
        return base

    def text_to_image(self, prompt: str, ref_assets: list | None = None,
                      out_path: str | None = None, seed: int | None = None,
                      ref_image: str | None = None, lora: str | None = None,
                      ipa_weight: float = 0.85, ipa_profile: str | None = None,
                      ipa_faceidv2: float = 3.0,
                      lora_strength: float = 1.0) -> dict:
        """文生图（关键帧生成；ComfyUI/SDXL，经网关标签路由 preview/quality）

        :param out_path: 产物落盘路径（缺省 /tmp/yyc3_t2i_<ts>.png）
        :param seed: 固定种子（身份锁定重生成；缺省随机）
        :param ref_image: IPAdapter 参考图文件名（ComfyUI/input/ 内；身份锚定）
        :param lora: LoRA 文件名（ComfyUI/models/loras/ 内；combo 生产配置透传）
        :param ipa_weight: IPAdapter 权重（combo 实证 LoRA 组合时 0.15 最优；
                           instantid 档冠军配置 0.6）
        :param ipa_profile: 身份锚定档位（plus_face 默认/faceid/instantid，透传）
        :param ipa_faceidv2: faceid 档 weight_faceidv2（评测冠军配置 fv3.0）
        :param lora_strength: LoRA 强度（默认 1.0 零变更；instantid 档冠军 0.6）
        :return: {"status": "ok|stub|stub_fallback", "image_path"(ok 时), ...}
        """
        base = {"task_type": "text_to_image",
                "prompt": prompt, "ref_count": len(ref_assets or [])}
        if self.comfy.enabled:
            try:
                if not out_path:
                    out_path = f"/tmp/yyc3_t2i_{int(time.time() * 1000)}.png"
                result = self.comfy.generate_image(prompt, out_path, seed=seed,
                                                   ref_image=ref_image, lora=lora,
                                                   ipa_weight=ipa_weight,
                                                   ipa_profile=ipa_profile,
                                                   ipa_faceidv2=ipa_faceidv2,
                                                   lora_strength=lora_strength)
                result.update(base)
                return result
            except Exception as e:  # noqa: BLE001  生成失败回落桩（永不断流）
                print(f"[DramaToolGateway] ComfyUI 文生图失败，回落 stub：{e}")
                base["status"] = "stub_fallback"
                base["error"] = str(e)[:120]
                return base
        base["status"] = "stub"
        return base

    def image_to_video(self, image_ref: str, motion_prompt: str = "") -> dict:
        """图生视频（对接 MiniMax-H3：Mac剪枝版预览 / DGX NF4批量）

        v1.1 真实对接：经 H3 agent 网关下发任务——
          image_ref     → H3 批次号（如 "93"，任务落在 output_batch93/）
          motion_prompt → 提示词文件路径（.txt，经 --prompt-file 注入）
        未配置 H3_AGENT_GATEWAY / 未配置密钥 / 网关不可达时回落
        stub_fallback（本地调试链路永不断流，符合五高-高可用）。
        """
        try:
            result = self.h3.generate_single(
                batch=str(image_ref),
                prompt_file=(motion_prompt if motion_prompt.endswith(".txt") else ""))
        except Exception as e:
            return {"task_type": "image_to_video", "status": "stub_fallback",
                    "image_ref": image_ref, "reason": str(e)}
        return {"task_type": "image_to_video", "status": "submitted",
                "image_ref": image_ref,
                "trace_id": result.get("trace_id"),
                "result": result.get("result")}

    def sync_score(self, clip_dir: str = "") -> dict:
        """口型同步评分（对接 syncnet_service :42218；<0.75 打回重生成）

        :param clip_dir: 裁切轨目录（run_pipeline 产脸裁切输出，含 *.avi）
        :return: {"status": "ok|stub|stub_fallback", "passed", "results"...}
        """
        import json as _json
        import urllib.request as _rq
        base = os.getenv("SYNCNET_API_URL", "").rstrip("/")
        if not base or not clip_dir:
            return {"task_type": "sync_score", "status": "stub",
                    "clip_ref": clip_dir, "threshold": 0.75}
        try:
            # SSRF 三道闸（同 TTSClient：①协议 ②主机白名单 ③解析 IP 边界）
            import ipaddress as _ipa
            import socket as _sk
            from urllib.parse import urlparse as _up
            u = _up(base)
            host = (u.hostname or "").lower()
            allowed = {h.strip().lower() for h in os.getenv(
                "SYNCNET_ALLOWED_HOSTS", "localhost,127.0.0.1,::1").split(",")
                if h.strip()}
            if u.scheme not in ("http", "https") or not host:
                raise PermissionError(f"SYNCNET_API_URL 非法 URL（须为 http/https）")
            if host not in allowed:
                raise PermissionError(f"SYNCNET_API_URL 主机不在白名单: {host}")
            for sa in {info[4][0] for info in _sk.getaddrinfo(host, None)}:
                ip = _ipa.ip_address(sa)
                if ip.is_loopback:
                    continue
                if ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
                    raise PermissionError(f"SSRF 防护：SYNCNET 解析地址 {ip} 不可用")
            body = _json.dumps({"clip_dir": clip_dir}).encode()
            req = _rq.Request(f"{base}/v1/sync/score", data=body,
                              headers={"Content-Type": "application/json"})
            with _rq.urlopen(req, timeout=int(os.getenv("SYNCNET_TIMEOUT", "600"))) as r:
                result = _json.loads(r.read().decode())
            result.update(task_type="sync_score", clip_ref=clip_dir, threshold=0.75)
            return result
        except Exception as e:  # noqa: BLE001  服务不可达回落 stub（永不断流）
            return {"task_type": "sync_score", "status": "stub_fallback",
                    "clip_ref": clip_dir, "threshold": 0.75,
                    "error": str(e)[:120]}

    def compose(self, timeline: list) -> dict:
        """后期合成（Mac Media Engine VideoToolbox 硬件加速）"""
        return {"task_type": "compose", "status": "stub", "segments": len(timeline)}


class DramaStageAdapter:
    """漫剧六阶段编排适配器

    职责：
    1. 阶段状态机管理：pending→running→passed/rework/blocked（可回退，拒绝单向车道）
    2. 复用九步闭环引擎：每阶段以 scene 分支调用 AIFamilyOrchestrator.execute
    3. 资产记忆bank：阶段产物登记（对标 AniME Asset Memory Bank / ArcReel Character DNA）
    4. 状态事件落位：projects/{project_id}/state/（六环节埋点，对齐完整版文件树）
    """

    def __init__(self, project_id: str):
        self.project_id = project_id
        self.engine = AIFamilyOrchestrator()
        self.tools = DramaToolGateway()
        # 资产记忆库：character DNA / 场景 / 道具 → 后续阶段一致性锚点
        self.asset_memory = {"characters": {}, "scenes": {}, "props": {}}
        # 阶段状态表：{stage: {"status", "qc_score", "attempts", "updated_at"}}
        self.stage_state = {s: {"status": StageStatus.PENDING.value,
                                "qc_score": None, "attempts": 0,
                                "updated_at": None} for s in Stage}

    # ---------------- 阶段状态机 ----------------
    def _update_state(self, stage: Stage, status: StageStatus,
                      qc_score: float | None = None):
        st = self.stage_state[stage]
        st.update({"status": status.value, "updated_at": time.strftime("%H:%M:%S"),
                   "attempts": st["attempts"] + 1})
        if qc_score is not None:
            st["qc_score"] = qc_score
        print(f"[状态机] {stage.value} → {status.value}")

    def rewind(self, stage: Stage):
        """阶段回退（反「单向车道」：任一阶段可打回上游重做）"""
        self._update_state(stage, StageStatus.PENDING)
        print(f"[状态机] {stage.value} 已回退，可重做")

    # ---------------- 阶段执行 ----------------
    def run_stage(self, stage: Stage, brief: str, user_id: str = "default_user") -> dict:
        """执行单个漫剧生产阶段

        :param brief: 该阶段的创作指令（如剧本大纲/分镜要求/运营目标）
        :return: 阶段执行结果（含九步闭环产出 + 状态机记录）
        """
        scene = STAGE_SCENE_MAP[stage]["scene"]
        print(f"\n{'='*60}\n[漫剧阶段] {stage.value}（场景{scene}｜主责：{'、'.join(STAGE_OWNERS[stage])}）\n{'='*60}")
        self._update_state(stage, StageStatus.RUNNING)

        # 复用 ReAct-C 九步闭环（安全→路由→RAG→执行→质检→审计→画像）
        result = self.engine.execute(brief, user_id=user_id, scene=scene)

        if result["status"] == "blocked":
            self._update_state(stage, StageStatus.BLOCKED)
            return result

        # 质检分回填状态机（格物宗师 ≥80 红线）
        qc = next((s for s in result["steps"] if s["step"] == "quality_check"), None)
        qc_score = qc["result"]["score"] if qc else None
        passed = bool(qc and qc["result"]["passed"])
        self._update_state(stage, StageStatus.PASSED if passed else StageStatus.REWORK,
                           qc_score=qc_score)

        # 阶段产物登记资产记忆库（一致性锚点）
        self.asset_memory.setdefault("artifacts", {})[stage.value] = {
            "brief": brief, "output_digest": result["final_output"][:200],
            "trace_id": result["trace_id"],
        }
        return result

    def run_pipeline(self, briefs: dict, user_id: str = "default_user") -> dict:
        """顺序执行全六阶段（可中断：rework/blocked 阶段停止流水线）

        :param briefs: {Stage: 阶段创作指令}
        """
        pipeline = {"project_id": self.project_id,
                    "stages": {}, "halted_at": None, "status": "success"}
        for stage in Stage:
            if briefs.get(stage) is None:
                continue
            r = self.run_stage(stage, briefs[stage], user_id)
            pipeline["stages"][stage.value] = {
                "status": self.stage_state[stage]["status"],
                "qc_score": self.stage_state[stage]["qc_score"],
                "trace_id": r.get("trace_id"),
            }
            if (self.stage_state[stage]["status"]
                    in (StageStatus.REWORK.value, StageStatus.BLOCKED.value)):
                pipeline["halted_at"] = stage.value
                pipeline["status"] = self.stage_state[stage]["status"]
                break  # 质量闭环：打回后停止，待修正后 rewind 重跑
        return pipeline

    def snapshot(self) -> dict:
        """项目状态快照（写入 projects/{id}/state/ 的标准化事件）"""
        return {"project_id": self.project_id,
                "stage_state": {k.value: v for k, v in self.stage_state.items()},
                "assets_indexed": {k: len(v) for k, v in self.asset_memory.items()},
                "subdirs": PROJECT_SUBDIRS}


# -------------------------- 端到端演示 --------------------------
if __name__ == "__main__":
    adapter = DramaStageAdapter(project_id="demo_001")

    pipeline = adapter.run_pipeline({
        Stage.CREATIVE_KICKOFF: "立项：古风言情漫剧《云鬓》，女主设定+三集钩子规划",
        Stage.SCRIPT_STORYBOARD: "将第一集大纲拆解为12字段分镜JSON，含景别/运镜/时长",
        # 后续阶段按需补充 brief
    })

    print("\n📌 流水线结果：")
    print(pipeline)
    print("\n📌 项目状态快照（→ projects/demo_001/state/）：")
    print(adapter.snapshot())
