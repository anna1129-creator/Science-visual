"""입체 화학: R/S · E/Z, 분자 전체가 카이랄인지, 거울상 이성질체 만들기.

R/S 는 3D 파일이면 원자 좌표에서, 2D 파일이면 쐐기 결합 표시에서 정한다(파일에 없는 것은 짐작하지 않는다).
"""

from __future__ import annotations

from rdkit import Chem
from rdkit.Chem import rdCIPLabeler  # INVERT 표가 불러올 때 Chem 을 써서 여기는 바로 불러옴(약 0.6초)

CIP_LIMIT = 1000
INVERT = {
    Chem.ChiralType.CHI_TETRAHEDRAL_CW: Chem.ChiralType.CHI_TETRAHEDRAL_CCW,
    Chem.ChiralType.CHI_TETRAHEDRAL_CCW: Chem.ChiralType.CHI_TETRAHEDRAL_CW,
}
METHOD_NEW = "RDKit rdCIPLabeler (new CIP rules)"
METHOD_LEGACY = "RDKit legacy CIP (approximate; used above {limit} heavy atoms)"
METHOD_LEGACY_TIMEOUT = "RDKit legacy CIP (approximate; the new CIP labeler hit its iteration limit)"
CIP_MAX_ITERATIONS = 1_250_000
STATUS_RULE = (
    "chiral if the canonical isomeric SMILES differs from that of the mirror image "
    "(all tetrahedral centers inverted); axial and planar chirality are not evaluated"
)


def perceive(mol: Chem.Mol, dim: str) -> tuple[Chem.Mol, str]:
    """입체 정보 붙이기. 3D 는 좌표에서, 2D 는 파일의 쐐기에서(읽을 때 이미 붙음).

    수소를 뺀 분자로 판단한다. PDB 에서 읽은 수소 결합은 종류가 비어 있어 순위 매기기를 깨뜨리기 때문이다.
    원래 원자 번호는 원자마다 'source_index' 로 남긴다.
    """
    mol = Chem.Mol(mol)
    for atom in mol.GetAtoms():
        atom.SetIntProp("source_index", atom.GetIdx())
    heavy = Chem.RemoveHs(mol, sanitize=True)
    if dim == "3d":
        Chem.AssignStereochemistryFrom3D(heavy, confId=0, replaceExistingTags=True)
        return heavy, "3d_coordinates"
    Chem.AssignStereochemistry(heavy, cleanIt=True, force=True)
    return heavy, "wedge_bonds"


def _label(mol: Chem.Mol) -> str:
    """CIP 표시를 붙이고 쓴 방법을 돌려준다.

    새 규칙은 대칭이 심한 구조에서 오래 걸릴 수 있어 반복 한도(약 1초)를 두고, 넘으면 예전 방식 결과를 쓴다.
    """
    if mol.GetNumHeavyAtoms() > CIP_LIMIT:
        return METHOD_LEGACY.format(limit=CIP_LIMIT)
    try:
        rdCIPLabeler.AssignCIPLabels(mol, maxRecursiveIterations=CIP_MAX_ITERATIONS)
    except RuntimeError:
        return METHOD_LEGACY_TIMEOUT
    return METHOD_NEW


def mirror(mol: Chem.Mol) -> Chem.Mol:
    """거울상: x 좌표 부호를 바꾸고 사면체 중심 표시를 모두 뒤집는다(좌표와 표시가 서로 맞게)."""
    out = Chem.RWMol(mol)
    for atom in out.GetAtoms():
        tag = atom.GetChiralTag()
        if tag in INVERT:
            atom.SetChiralTag(INVERT[tag])
    for conf in out.GetConformers():
        for i in range(out.GetNumAtoms()):
            p = conf.GetAtomPosition(i)
            conf.SetAtomPosition(i, (-p.x, p.y, p.z))
    return out.GetMol()


def analyze(mol: Chem.Mol, dim: str) -> dict:
    """입체 중심 · 이중 결합 E/Z · 분자 전체 판정."""
    mol, source = perceive(mol, dim)
    method = _label(mol)
    centers = []
    for index, label in Chem.FindMolChiralCenters(mol, includeUnassigned=True, useLegacyImplementation=False):
        atom = mol.GetAtomWithIdx(index)
        centers.append({"atom": atom.GetIntProp("source_index"), "element": atom.GetSymbol(), "label": label})
    double_bonds = []
    for bond in mol.GetBonds():
        code = bond.GetPropsAsDict().get("_CIPCode")
        if bond.GetBondType() == Chem.BondType.DOUBLE and code in ("E", "Z", "e", "z"):
            ends = [bond.GetBeginAtom().GetIntProp("source_index"), bond.GetEndAtom().GetIntProp("source_index")]
            double_bonds.append({"atoms": ends, "label": code})
    smiles = Chem.MolToSmiles(mol)
    mirror_smiles = Chem.MolToSmiles(mirror(mol))
    assigned = [c for c in centers if c["label"] != "?"]
    unassigned = len(centers) - len(assigned)
    if unassigned:
        status = "undetermined"
    elif smiles != mirror_smiles:
        status = "chiral"
    elif sum(c["label"] in ("R", "S") for c in assigned) >= 2:
        status = "meso"
    else:
        status = "achiral"
    return {
        "status": status,
        "source": source,
        "centers": centers,
        "unassigned": unassigned,
        "double_bonds": double_bonds,
        "smiles": smiles,
        "mirror_smiles": mirror_smiles,
        "method": method,
        "rule": STATUS_RULE,
    }


def mirrored_file(mol: Chem.Mol, ext: str) -> tuple[str, bytes]:
    """거울상 이성질체 파일 내용(수소 포함, 읽은 그대로의 분자를 뒤집음). PDB 는 PDB 로(잔기 정보 유지), 나머지는 MOL 로."""
    flipped = mirror(mol)
    if ext == "pdb":
        return "pdb", Chem.MolToPDBBlock(flipped).encode()
    name = flipped.GetProp("_Name") if flipped.HasProp("_Name") else ""
    flipped.SetProp("_Name", f"{name} (mirror image: x -> -x)".strip()[:80])
    return "mol", Chem.MolToMolBlock(flipped, includeStereo=True).encode()
