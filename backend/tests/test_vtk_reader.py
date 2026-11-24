import numpy as np
import pytest
import pyvista as pv

from app.datasets import vtk_reader as reader
from app.datasets.issues import DataError


def write(tmp_path, name: str, content: str | bytes):
    """파일 쓰기."""
    path = tmp_path / name
    path.write_bytes(content.encode() if isinstance(content, str) else content)
    return path


TRUNCATED_LEGACY = "# vtk DataFile Version 3.0\nx\nASCII\nDATASET POLYDATA\nPOINTS 3 float\n0 0"


def test_check_header_legacy_ok(tmp_path):
    reader.check_header(write(tmp_path, "a.vtk", "# vtk DataFile Version 3.0\n"), "vtk")


def test_check_header_legacy_bad(tmp_path):
    with pytest.raises(DataError) as err:
        reader.check_header(write(tmp_path, "a.vtk", "hello"), "vtk")
    assert err.value.code == "vtk_bad_header"


@pytest.mark.parametrize("quote", ['"', "'"])
def test_check_header_xml_ok(tmp_path, quote):
    content = f"<?xml version=\"1.0\"?>\n<VTKFile type={quote}PolyData{quote} version=\"1.0\">"
    reader.check_header(write(tmp_path, "a.vtp", content), "vtp")


def test_check_header_xml_type_mismatch(tmp_path):
    with pytest.raises(DataError) as err:
        reader.check_header(write(tmp_path, "a.vtu", '<VTKFile type="PolyData">'), "vtu")
    assert err.value.code == "vtk_type_mismatch"
    assert err.value.params == {"declared": "PolyData", "expected": "UnstructuredGrid"}


def test_check_header_xml_missing_tag(tmp_path):
    with pytest.raises(DataError) as err:
        reader.check_header(write(tmp_path, "a.vti", "<html></html>"), "vti")
    assert err.value.code == "vtk_bad_header"


def test_parse_messages():
    text = (
        "ERROR: In vtkXMLParser.cxx, line 368\nvtkXMLDataParser (0x1): Error parsing XML\n\n\n"
        "Generic Warning: In vtkDataReader.cxx, line 1526\nError reading ascii data.\n\n"
        "Warning: In a.cxx, line 1\nsomething odd\n"
    )
    assert reader.parse_messages(text) == [
        ("error", "vtkXMLDataParser (0x1): Error parsing XML"),
        ("error", "Error reading ascii data."),
        ("warning", "something odd"),
    ]


def test_parse_messages_empty():
    assert reader.parse_messages("") == []


def test_read_mesh_ok(tmp_path):
    path = tmp_path / "s.vtp"
    pv.Sphere().save(str(path))
    mesh, warnings = reader.read_mesh(path, "vtp")
    assert mesh.n_points == pv.Sphere().n_points
    assert warnings == []


def test_truncated_legacy_file_is_rejected(tmp_path):
    """pyvista 는 경고만 내고 빈 메모리 값을 돌려준다. 그 값을 쓰면 안 된다."""
    with pytest.raises(DataError) as err:
        reader.read_mesh(write(tmp_path, "cut.vtk", TRUNCATED_LEGACY), "vtk")
    assert err.value.code == "vtk_read_error"
    assert "Error reading" in err.value.params["message"]


def test_broken_xml_rejected(tmp_path):
    with pytest.raises(DataError) as err:
        reader.read_mesh(write(tmp_path, "bad.vtu", "<VTKFile type='UnstructuredGrid'>garbage"), "vtu")
    assert err.value.code == "vtk_read_error"


def test_reader_restores_output_window(tmp_path):
    import vtk

    before = vtk.vtkOutputWindow.GetInstance()
    with pytest.raises(DataError):
        reader.read_mesh(write(tmp_path, "cut.vtk", TRUNCATED_LEGACY), "vtk")
    assert vtk.vtkOutputWindow.GetInstance() is before


def test_cell_types_polydata():
    assert reader.cell_types(pv.Sphere()) == {"polys": pv.Sphere().n_cells}


def test_cell_types_unstructured():
    grid = pv.ImageData(dimensions=(3, 3, 3)).cast_to_unstructured_grid()
    assert reader.cell_types(grid) == {"VOXEL": 8}


def test_cell_types_image():
    assert reader.cell_types(pv.ImageData(dimensions=(3, 3, 3))) == {"VOXEL": 8}


def test_surface_of_volume_is_outer_shell():
    grid = pv.ImageData(dimensions=(4, 4, 4))
    shell = reader.surface(grid)
    assert reader.has_faces(shell)
    assert shell.n_cells == 6 * 3 * 3
    points = np.asarray(shell.points)
    on_boundary = ((points == 0) | (points == 3)).any(axis=1)
    assert on_boundary.all()


def test_surface_keeps_point_values_exactly():
    grid = pv.ImageData(dimensions=(4, 4, 4)).cast_to_unstructured_grid()
    grid.point_data["v"] = np.asarray(grid.points)[:, 0] * 10 + 0.123456789
    shell = reader.surface(grid)
    expected = np.asarray(shell.points)[:, 0] * 10 + 0.123456789
    assert np.array_equal(np.asarray(shell.point_data["v"]), expected)


def test_triangles_copy_cell_values():
    quad = pv.Plane(i_resolution=1, j_resolution=1)
    quad.cell_data["c"] = np.array([7.5])
    tri = reader.triangles(quad)
    assert tri.n_cells == 2
    assert np.array_equal(np.asarray(tri.cell_data["c"]), [7.5, 7.5])


def mixed_poly() -> pv.PolyData:
    """점 1 · 선 1 · 사각형 1 이 섞인 PolyData. 셀 값 10 · 20 · 30."""
    points = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]], dtype=float)
    poly = pv.PolyData(points, faces=[4, 0, 1, 2, 3])
    poly.verts = np.array([1, 0])
    poly.lines = np.array([2, 0, 1])
    poly.cell_data["c"] = np.array([10.0, 20.0, 30.0])
    return poly


def test_triangles_drop_verts_and_lines():
    tri = reader.triangles(mixed_poly())
    assert tri.n_cells == 2
    assert tri.GetNumberOfLines() == 0 and tri.GetNumberOfVerts() == 0


def test_triangles_keep_face_values_when_lines_present():
    """VTK 필터에 그대로 넣으면 선 셀 값에 빈 메모리 값이 들어갔다."""
    tri = reader.triangles(mixed_poly())
    assert np.array_equal(np.asarray(tri.cell_data["c"]), [30.0, 30.0])


def test_faces_only_slices_cell_values():
    faces = reader.faces_only(mixed_poly())
    assert faces.n_cells == 1
    assert np.array_equal(np.asarray(faces.cell_data["c"]), [30.0])


def test_triangles_from_strips():
    points = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], dtype=float)
    strip = pv.PolyData(points, strips=np.array([4, 0, 1, 2, 3]))
    assert strip.n_cells == 1
    strip.cell_data["c"] = np.array([5.0])
    tri = reader.triangles(strip)
    assert tri.n_cells == 2
    assert np.array_equal(np.asarray(tri.cell_data["c"]), [5.0, 5.0])


def test_time_value_from_field_data():
    mesh = pv.Sphere()
    mesh.field_data["TimeValue"] = [2.5]
    assert reader.time_value(mesh) == ("TimeValue", 2.5)


def test_time_value_none():
    assert reader.time_value(pv.Sphere()) is None


def test_read_mesh_without_extension(tmp_path):
    """원본은 해시 이름(확장자 없음)으로 저장된다."""
    source = tmp_path / "s.vtp"
    pv.Sphere().save(str(source))
    hashed = tmp_path / ("a" * 64)
    hashed.write_bytes(source.read_bytes())
    mesh, _ = reader.read_mesh(hashed, "vtp")
    assert mesh.n_points == pv.Sphere().n_points
