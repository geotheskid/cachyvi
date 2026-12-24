"""Vulkan pipeline configuration and NVIDIA-specific optimizations."""

import subprocess
import json
import re
from dataclasses import dataclass, field
from typing import Optional
from pathlib import Path


@dataclass
class VulkanCapabilities:
    api_version: str = "0.0.0"
    driver_version: str = ""
    device_name: str = ""
    device_type: str = ""
    extensions: list[str] = field(default_factory=list)
    max_image_dimension_2d: int = 0
    max_framebuffer_width: int = 0
    max_framebuffer_height: int = 0
    max_push_constants_size: int = 0
    max_memory_allocation_count: int = 0
    max_sampler_allocation_count: int = 0
    max_bound_descriptor_sets: int = 0
    timestamp_compute_and_graphics: bool = False
    sparse_binding: bool = False
    geometry_shader: bool = False
    tessellation_shader: bool = False
    multi_viewport: bool = False
    ray_tracing_pipeline: bool = False
    acceleration_structure: bool = False
    ray_query: bool = False
    mesh_shader: bool = False
    descriptor_indexing: bool = False


NVIDIA_REQUIRED_EXTENSIONS = [
    "VK_KHR_swapchain",
    "VK_KHR_dynamic_rendering",
    "VK_KHR_synchronization2",
    "VK_KHR_maintenance4",
    "VK_EXT_descriptor_indexing",
]

NVIDIA_OPTIONAL_EXTENSIONS = [
    "VK_KHR_ray_tracing_pipeline",
    "VK_KHR_acceleration_structure",
    "VK_KHR_ray_query",
    "VK_NV_ray_tracing",
    "VK_NV_mesh_shader",
    "VK_EXT_mesh_shader",
    "VK_NV_device_diagnostic_checkpoints",
    "VK_NV_device_diagnostics_config",
    "VK_KHR_shader_clock",
    "VK_NV_shader_subgroup_partitioned",
]


def probe_vulkan() -> Optional[VulkanCapabilities]:
    """Probe Vulkan capabilities via vulkaninfo."""
    try:
        result = subprocess.run(
            ["vulkaninfo", "--json"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if result.returncode != 0:
            return None

        data = json.loads(result.stdout)
    except (subprocess.TimeoutExpired, FileNotFoundError, json.JSONDecodeError):
        return None

    caps = VulkanCapabilities()

    # API and driver version
    if "VkPhysicalDeviceProperties" in data:
        props = data["VkPhysicalDeviceProperties"]
        api_ver = props.get("apiVersion", 0)
        if isinstance(api_ver, int):
            major = (api_ver >> 22) & 0x3FF
            minor = (api_ver >> 12) & 0x3FF
            patch = api_ver & 0xFFF
            caps.api_version = f"{major}.{minor}.{patch}"
        caps.device_name = props.get("deviceName", "")
        caps.driver_version = str(props.get("driverVersion", ""))

        device_type_map = {0: "other", 1: "integrated", 2: "discrete", 3: "virtual", 4: "cpu"}
        caps.device_type = device_type_map.get(props.get("deviceType", 0), "unknown")

        limits = props.get("limits", {})
        caps.max_image_dimension_2d = limits.get("maxImageDimension2D", 0)
        caps.max_framebuffer_width = limits.get("maxFramebufferWidth", 0)
        caps.max_framebuffer_height = limits.get("maxFramebufferHeight", 0)
        caps.max_push_constants_size = limits.get("maxPushConstantsSize", 0)
        caps.max_memory_allocation_count = limits.get("maxMemoryAllocationCount", 0)
        caps.max_sampler_allocation_count = limits.get("maxSamplerAllocationCount", 0)
        caps.max_bound_descriptor_sets = limits.get("maxBoundDescriptorSets", 0)
        caps.timestamp_compute_and_graphics = limits.get("timestampComputeAndGraphics", False)

    # Extensions
    if "ArrayOfVkExtensionProperties" in data:
        caps.extensions = [ext.get("extensionName", "") for ext in data["ArrayOfVkExtensionProperties"]]

    # Feature flags
    if "VkPhysicalDeviceFeatures" in data:
        features = data["VkPhysicalDeviceFeatures"]
        caps.sparse_binding = features.get("sparseBinding", False)
        caps.geometry_shader = features.get("geometryShader", False)
        caps.tessellation_shader = features.get("tessellationShader", False)
        caps.multi_viewport = features.get("multiViewport", False)

    # Ray tracing / mesh shader from extensions
    caps.ray_tracing_pipeline = "VK_KHR_ray_tracing_pipeline" in caps.extensions
    caps.acceleration_structure = "VK_KHR_acceleration_structure" in caps.extensions
    caps.ray_query = "VK_KHR_ray_query" in caps.extensions
    caps.mesh_shader = "VK_EXT_mesh_shader" in caps.extensions or "VK_NV_mesh_shader" in caps.extensions
    caps.descriptor_indexing = "VK_EXT_descriptor_indexing" in caps.extensions

    return caps


def check_missing_extensions(caps: VulkanCapabilities) -> list[str]:
    """Return required Vulkan extensions not supported by the GPU."""
    return [ext for ext in NVIDIA_REQUIRED_EXTENSIONS if ext not in caps.extensions]


def get_optimal_extensions(caps: VulkanCapabilities) -> list[str]:
    """Return the optimal set of extensions to enable."""
    enabled = [ext for ext in NVIDIA_REQUIRED_EXTENSIONS if ext in caps.extensions]
    enabled.extend(ext for ext in NVIDIA_OPTIONAL_EXTENSIONS if ext in caps.extensions)
    return enabled


def find_nvidia_icd() -> Optional[Path]:
    """Find the NVIDIA Vulkan ICD JSON file."""
    search_paths = [
        Path("/usr/share/vulkan/icd.d/nvidia_icd.json"),
        Path("/etc/vulkan/icd.d/nvidia_icd.json"),
        Path("/usr/share/vulkan/icd.d/nvidia_layers.json"),
        Path("/usr/lib/x86_64-linux-gnu/vulkan/icd.d/nvidia_icd.json"),
        Path("/usr/lib64/vulkan/icd.d/nvidia_icd.json"),
    ]
    for path in search_paths:
        if path.exists():
            return path
    return None


def build_vulkan_env(caps: VulkanCapabilities) -> dict[str, str]:
    """Build Vulkan-specific environment variables for NVIDIA."""
    env = {}

    # Force NVIDIA ICD
    icd = find_nvidia_icd()
    if icd:
        env["VK_ICD_FILENAMES"] = str(icd)
    env["VK_DRIVER_FILES"] = env.get("VK_ICD_FILENAMES", "")

    # NVIDIA Vulkan layer optimizations
    env["VK_LAYER_NV_optimus"] = "NVIDIA_only"
    env["__GL_THREADED_OPTIMIZATIONS"] = "1"
    env["__GL_YIELD"] = "NOTHING"
    env["__GL_SHADER_DISK_CACHE"] = "1"
    env["__GL_SHADER_DISK_CACHE_SKIP_CLEANUP"] = "1"

    # Async compute
    if caps.timestamp_compute_and_graphics:
        env["DXVK_ASYNC"] = "1"

    # Ray tracing
    if caps.ray_tracing_pipeline:
        env["PROTON_ENABLE_NVAPI"] = "1"
        env["PROTON_ENABLE_NGX_UPDATER"] = "1"
        env["DXVK_ENABLE_NVAPI"] = "1"

    return env


def generate_vulkan_report(caps: VulkanCapabilities) -> str:
    """Generate a human-readable Vulkan capability report."""
    lines = [
        "═══ Vulkan Capabilities ═══",
        f"API Version:        {caps.api_version}",
        f"Device:             {caps.device_name}",
        f"Type:               {caps.device_type}",
        f"Driver:             {caps.driver_version}",
        "",
        "── Features ──",
        f"Ray Tracing:        {'✓' if caps.ray_tracing_pipeline else '✗'}",
        f"Accel Structure:    {'✓' if caps.acceleration_structure else '✗'}",
        f"Ray Query:          {'✓' if caps.ray_query else '✗'}",
        f"Mesh Shader:        {'✓' if caps.mesh_shader else '✗'}",
        f"Geometry Shader:    {'✓' if caps.geometry_shader else '✗'}",
        f"Tessellation:       {'✓' if caps.tessellation_shader else '✗'}",
        f"Sparse Binding:     {'✓' if caps.sparse_binding else '✗'}",
        f"Descriptor Index:   {'✓' if caps.descriptor_indexing else '✗'}",
        "",
        "── Limits ──",
        f"Max Image 2D:       {caps.max_image_dimension_2d}",
        f"Max Framebuffer:    {caps.max_framebuffer_width}x{caps.max_framebuffer_height}",
        f"Max Descriptors:    {caps.max_bound_descriptor_sets}",
        f"Max Allocations:    {caps.max_memory_allocation_count}",
        "",
        f"── Extensions ({len(caps.extensions)} total) ──",
    ]

    missing = check_missing_extensions(caps)
    if missing:
        lines.append(f"⚠ Missing required: {', '.join(missing)}")
    else:
        lines.append("✓ All required extensions present")

    optimal = [e for e in NVIDIA_OPTIONAL_EXTENSIONS if e in caps.extensions]
    if optimal:
        lines.append(f"✓ Optional enabled: {len(optimal)}/{len(NVIDIA_OPTIONAL_EXTENSIONS)}")

    return "\n".join(lines)
