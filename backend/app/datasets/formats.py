from pathlib import PurePath

FORMATS = (
    {"ext": "csv", "label": "CSV", "category": "general", "implemented": True},
    {"ext": "json", "label": "JSON", "category": "general", "implemented": False},
    {"ext": "vtk", "label": "VTK (legacy)", "category": "simulation", "implemented": True},
    {"ext": "vtu", "label": "VTU", "category": "simulation", "implemented": True},
    {"ext": "vtp", "label": "VTP", "category": "simulation", "implemented": True},
    {"ext": "vti", "label": "VTI", "category": "simulation", "implemented": True},
    {"ext": "zip", "label": "OpenFOAM case (zip)", "category": "simulation", "implemented": True},
    {"ext": "xdmf", "label": "XDMF", "category": "simulation", "implemented": False},
    {"ext": "h5", "label": "HDF5", "category": "simulation", "implemented": False},
    {"ext": "stl", "label": "STL", "category": "model", "implemented": False},
    {"ext": "ply", "label": "PLY", "category": "model", "implemented": False},
    {"ext": "glb", "label": "GLB", "category": "model", "implemented": False},
    {"ext": "gltf", "label": "glTF", "category": "model", "implemented": False},
    {"ext": "pdb", "label": "PDB", "category": "molecular", "implemented": True},
    {"ext": "mol", "label": "MOL (MDL Molfile)", "category": "molecular", "implemented": True},
    {"ext": "sdf", "label": "SDF", "category": "molecular", "implemented": True},
    {"ext": "cif", "label": "mmCIF", "category": "molecular", "implemented": False},
    {"ext": "xyz", "label": "XYZ", "category": "molecular", "implemented": False},
    {"ext": "nii", "label": "NIfTI", "category": "medical", "implemented": False},
    {"ext": "nrrd", "label": "NRRD", "category": "medical", "implemented": False},
    {"ext": "dcm", "label": "DICOM", "category": "medical", "implemented": False},
    {"ext": "png", "label": "PNG", "category": "image", "implemented": False},
    {"ext": "jpg", "label": "JPG", "category": "image", "implemented": False},
    {"ext": "tiff", "label": "TIFF", "category": "image", "implemented": False},
)
IMPLEMENTED = tuple(f["ext"] for f in FORMATS if f["implemented"])
VTK_FORMATS = ("vtk", "vtu", "vtp", "vti")


def extension(filename: str) -> str:
    """소문자 확장자(점 없이)."""
    return PurePath(filename).suffix.lower().lstrip(".")


def is_supported(filename: str) -> bool:
    """지금 실제로 읽을 수 있는 형식인지."""
    return extension(filename) in IMPLEMENTED
