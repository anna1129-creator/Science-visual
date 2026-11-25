"use client";

import { useState, type DragEvent } from "react";
import { ConfirmDialog } from "@/components/Dialog";
import { Button, Select } from "@/components/ui";
import { useI18n } from "@/i18n/I18nProvider";
import type { MessageKey } from "@/i18n/messages";
import type { ObjectType, SceneObject, ShapeKind } from "@/lib/api/types";
import { applyPreset, lookFor, modelInfo, useChiralCatalog } from "../chirality/structures/catalog";
import { chiralObject, geometryObject, groupObject, lightObject } from "../state/defaults";
import {
  addObject,
  duplicateObject,
  findObject,
  groupObjects,
  moveObject,
  removeObject,
  renameObject,
  ungroup,
  updateObject,
  type DropPosition,
} from "../state/sceneOps";
import { useEditor } from "../state/store";
import { flattenTree } from "../state/tree";

const TYPE_MARK: Record<ObjectType, string> = { group: "▣", geometry: "◆", dataset: "◉", light: "✶", analysis: "◈" };
const ADD_CHOICES: [string, MessageKey][] = [
  ["group", "hierarchy.addGroup"],
  ["box", "hierarchy.addBox"],
  ["sphere", "hierarchy.addSphere"],
  ["plane", "hierarchy.addPlane"],
  ["helix", "hierarchy.addHelix"],
  ["directional", "hierarchy.addDirectional"],
  ["ambient", "hierarchy.addAmbient"],
];

function dropPosition(e: DragEvent<HTMLElement>, isGroup: boolean): DropPosition {
  const rect = e.currentTarget.getBoundingClientRect();
  const y = (e.clientY - rect.top) / rect.height;
  if (isGroup && y > 0.3 && y < 0.7) return "inside";
  return y < 0.5 ? "before" : "after";
}

/** 장면 계층: 고르기 · 이름 바꾸기 · 숨기기 · 잠그기 · 복제 · 삭제 · 묶기 · 끌어 옮기기. */
export function SceneHierarchy() {
  const { t, tCode } = useI18n();
  const { catalog } = useChiralCatalog();
  const send = useEditor((s) => s.send);
  const scene = useEditor((s) => s.scene);
  const selectedId = useEditor((s) => s.selectedId);
  const checked = useEditor((s) => s.checked);
  const select = useEditor((s) => s.select);
  const toggleChecked = useEditor((s) => s.toggleChecked);
  const clearChecked = useEditor((s) => s.clearChecked);
  const edit = useEditor((s) => s.edit);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [renaming, setRenaming] = useState<string | null>(null);
  const [dragging, setDragging] = useState<string | null>(null);
  const [hint, setHint] = useState<{ id: string; position: DropPosition } | null>(null);
  const [deleting, setDeleting] = useState<SceneObject | null>(null);
  const rows = flattenTree(scene, collapsed);
  const selected = findObject(scene, selectedId);

  /** 카이랄 구조 넣기: 모양 기본값 또는 견본(출처 인용 포함). nm 크기라 넣은 뒤 화면을 맞춘다. */
  const addChiral = (choice: string) => {
    if (!catalog) return;
    const [kind, id] = choice.split(":");
    let obj: SceneObject | null = null;
    if (kind === "preset") {
      const preset = catalog.presets.find((p) => p.id === id);
      if (!preset) return;
      const applied = applyPreset(preset);
      obj = chiralObject(applied.chiral, applied.sources, lookFor(applied.chiral), tCode("chiral.presetName", id));
    } else {
      const info = modelInfo(catalog, id as never);
      if (!info) return;
      obj = chiralObject({ ...info.defaults }, {}, lookFor(info.defaults), tCode("chiral.model", id));
    }
    const parent = selected?.type === "group" ? selected.id : null;
    const created = obj;
    edit((s) => addObject(s, created, parent));
    select(created.id);
    send({ kind: "fit" });
  };

  const add = (choice: string) => {
    if (choice.startsWith("chiral:") || choice.startsWith("preset:")) {
      addChiral(choice);
      return;
    }
    const labels = Object.fromEntries(ADD_CHOICES.map(([k, label]) => [k, t(label)]));
    const obj =
      choice === "group"
        ? groupObject(labels.group)
        : choice === "directional" || choice === "ambient"
          ? lightObject(choice, labels[choice])
          : geometryObject(choice as ShapeKind, labels[choice]);
    const parent = selected?.type === "group" ? selected.id : null;
    edit((s) => addObject(s, obj, parent));
    select(obj.id);
  };

  const duplicate = () => {
    if (!selected) return;
    let created: string | null = null;
    edit((s) => {
      const result = duplicateObject(s, selected.id, t("hierarchy.copySuffix"));
      created = result.newId;
      return result.scene;
    });
    if (created) select(created);
  };

  const group = () => {
    const ids = checked.length ? checked : selected ? [selected.id] : [];
    if (!ids.length) return;
    const obj = groupObject(t("hierarchy.addGroup"));
    edit((s) => groupObjects(s, ids, obj));
    clearChecked();
    select(obj.id);
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap gap-1 border-b border-line p-2">
        <Select
          aria-label={t("hierarchy.add")}
          className="w-auto min-w-[96px] flex-1"
          value=""
          onChange={(e) => {
            if (e.target.value) add(e.target.value);
          }}
        >
          <option value="">+ {t("hierarchy.add")}</option>
          {ADD_CHOICES.map(([key, label]) => (
            <option key={key} value={key}>
              {t(label)}
            </option>
          ))}
          {catalog ? (
            <optgroup label={t("hierarchy.addChiral")}>
              {catalog.models.map((m) => (
                <option key={m.model} value={`chiral:${m.model}`}>
                  {tCode("chiral.model", m.model)}
                </option>
              ))}
              {catalog.presets.map((p) => (
                <option key={p.id} value={`preset:${p.id}`}>
                  {t("hierarchy.chiralPreset", { name: tCode("chiral.presetName", p.id) })}
                </option>
              ))}
            </optgroup>
          ) : null}
        </Select>
        <Button onClick={group} disabled={!checked.length && !selected} title={t("hierarchy.groupSelected")}>
          {t("hierarchy.groupSelected")}
        </Button>
        {selected?.type === "group" ? <Button onClick={() => edit((s) => ungroup(s, selected.id))}>{t("hierarchy.ungroup")}</Button> : null}
        <Button onClick={duplicate} disabled={!selected}>
          {t("common.duplicate")}
        </Button>
        <Button variant="danger" onClick={() => selected && setDeleting(selected)} disabled={!selected}>
          {t("common.delete")}
        </Button>
      </div>
      {rows.length === 0 ? <p className="p-3 text-[12px] text-muted">{t("hierarchy.empty")}</p> : null}
      <ul className="min-h-0 flex-1 overflow-auto py-1" role="tree" aria-label={t("editor.hierarchy")}>
        {rows.map(({ object, depth, hasChildren }) => {
          const isSelected = object.id === selectedId;
          const marker = hint?.id === object.id ? hint.position : null;
          return (
            <li
              key={object.id}
              role="treeitem"
              aria-selected={isSelected}
              aria-expanded={hasChildren ? !collapsed.has(object.id) : undefined}
              draggable={renaming !== object.id}
              onDragStart={(e) => {
                setDragging(object.id);
                e.dataTransfer.effectAllowed = "move";
              }}
              onDragEnd={() => {
                setDragging(null);
                setHint(null);
              }}
              onDragOver={(e) => {
                if (!dragging || dragging === object.id) return;
                e.preventDefault();
                setHint({ id: object.id, position: dropPosition(e, object.type === "group") });
              }}
              onDrop={(e) => {
                e.preventDefault();
                if (dragging && dragging !== object.id) {
                  const position = dropPosition(e, object.type === "group");
                  edit((s) => moveObject(s, dragging, object.id, position));
                }
                setDragging(null);
                setHint(null);
              }}
              onClick={() => select(object.id)}
              className={`group flex h-7 cursor-default items-center gap-1 pr-2 text-[12px] ${isSelected ? "bg-accent/15" : "hover:bg-panel-2"} ${
                marker === "before" ? "border-t border-accent" : marker === "after" ? "border-b border-accent" : marker === "inside" ? "outline outline-1 outline-accent" : ""
              }`}
              style={{ paddingLeft: 6 + depth * 14 }}
              title={t("hierarchy.dragHint")}
            >
              <input
                type="checkbox"
                aria-label={object.name}
                checked={checked.includes(object.id)}
                onClick={(e) => e.stopPropagation()}
                onChange={() => toggleChecked(object.id)}
                className="mr-0.5"
              />
              {hasChildren ? (
                <button
                  className="w-4 text-muted"
                  aria-label={collapsed.has(object.id) ? t("hierarchy.expand") : t("hierarchy.collapse")}
                  onClick={(e) => {
                    e.stopPropagation();
                    setCollapsed((prev) => {
                      const next = new Set(prev);
                      if (next.has(object.id)) next.delete(object.id);
                      else next.add(object.id);
                      return next;
                    });
                  }}
                >
                  {collapsed.has(object.id) ? "▸" : "▾"}
                </button>
              ) : (
                <span className="w-4" />
              )}
              <span aria-hidden className="w-4 text-center text-muted" title={t(`type.${object.type}`)}>
                {TYPE_MARK[object.type]}
              </span>
              {renaming === object.id ? (
                <input
                  autoFocus
                  defaultValue={object.name}
                  maxLength={120}
                  className="h-6 min-w-0 flex-1 rounded border border-accent bg-bg px-1"
                  onClick={(e) => e.stopPropagation()}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") (e.target as HTMLInputElement).blur();
                    if (e.key === "Escape") setRenaming(null);
                  }}
                  onBlur={(e) => {
                    const value = e.target.value;
                    edit((s) => renameObject(s, object.id, value));
                    setRenaming(null);
                  }}
                />
              ) : (
                <span
                  className={`min-w-0 flex-1 truncate ${object.visible ? "" : "text-muted line-through"}`}
                  onDoubleClick={() => setRenaming(object.id)}
                >
                  {object.name}
                </span>
              )}
              <button
                className="w-5 text-muted hover:text-ink"
                aria-label={object.visible ? t("hierarchy.hide") : t("hierarchy.show")}
                title={object.visible ? t("hierarchy.hide") : t("hierarchy.show")}
                onClick={(e) => {
                  e.stopPropagation();
                  edit((s) => updateObject(s, object.id, { visible: !object.visible }));
                }}
              >
                {object.visible ? "◐" : "○"}
              </button>
              <button
                className={`w-5 hover:text-ink ${object.locked ? "text-warn" : "text-muted"}`}
                aria-label={object.locked ? t("hierarchy.unlock") : t("hierarchy.lock")}
                title={object.locked ? t("hierarchy.unlock") : t("hierarchy.lock")}
                onClick={(e) => {
                  e.stopPropagation();
                  edit((s) => updateObject(s, object.id, { locked: !object.locked }));
                }}
              >
                {object.locked ? "■" : "□"}
              </button>
            </li>
          );
        })}
      </ul>
      {deleting ? (
        <ConfirmDialog
          danger
          message={t("hierarchy.confirmDelete", { name: deleting.name })}
          confirmLabel={t("common.delete")}
          onClose={() => setDeleting(null)}
          onConfirm={() => {
            edit((s) => removeObject(s, deleting.id));
            setDeleting(null);
          }}
        />
      ) : null}
    </div>
  );
}
