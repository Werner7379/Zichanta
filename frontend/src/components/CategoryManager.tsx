"use client";

import {
  createCategory,
  deleteCategory,
  fetchCategories,
  fetchCategoryAssets,
  formatCurrency,
  formatDate,
  upsertCategoryAsset,
  updateManualAsset,
} from "@/lib/api";
import type { AssetCategory, ManualAsset } from "@/lib/types";
import { FolderPlus, Pencil, Plus, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

interface Props {
  onSuccess: () => void;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  hideTrigger?: boolean;
}

export default function CategoryManager({ onSuccess, open: controlledOpen, onOpenChange, hideTrigger = false }: Props) {
  const [internalOpen, setInternalOpen] = useState(false);
  const open = controlledOpen ?? internalOpen;
  const setOpen = onOpenChange ?? setInternalOpen;
  const [categories, setCategories] = useState<AssetCategory[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [assets, setAssets] = useState<ManualAsset[]>([]);
  const [loading, setLoading] = useState(false);

  const [newCategoryName, setNewCategoryName] = useState("");
  const [assetForm, setAssetForm] = useState({
    name: "",
    value: "",
    currency: "CNY",
    note: "",
  });
  const [editingAsset, setEditingAsset] = useState<ManualAsset | null>(null);

  const loadCategories = useCallback(async () => {
    const data = await fetchCategories();
    setCategories(data.filter((c) => c.name !== "德意志银行"));
    if (data.length > 0 && selectedId === null) {
      setSelectedId(data[0].id);
    }
  }, [selectedId]);

  const loadAssets = useCallback(async (categoryId: number) => {
    const data = await fetchCategoryAssets(categoryId);
    setAssets(data);
  }, []);

  useEffect(() => {
    if (open) {
      loadCategories();
    }
  }, [open, loadCategories]);

  useEffect(() => {
    if (selectedId !== null && open) {
      loadAssets(selectedId);
    }
  }, [selectedId, open, loadAssets]);

  const handleCreateCategory = async () => {
    if (!newCategoryName.trim()) return;
    setLoading(true);
    try {
      const cat = await createCategory({ name: newCategoryName.trim() });
      setNewCategoryName("");
      await loadCategories();
      setSelectedId(cat.id);
    } catch (err) {
      alert(err instanceof Error ? err.message : "创建失败");
    } finally {
      setLoading(false);
    }
  };

  const handleDeleteCategory = async (id: number) => {
    if (!confirm("确定删除此类目及其所有资产？")) return;
    setLoading(true);
    try {
      await deleteCategory(id);
      setSelectedId(null);
      setAssets([]);
      await loadCategories();
      onSuccess();
    } catch (err) {
      alert(err instanceof Error ? err.message : "删除失败");
    } finally {
      setLoading(false);
    }
  };

  const handleSaveAsset = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedId === null) return;
    setLoading(true);
    try {
      if (editingAsset) {
        await updateManualAsset(editingAsset.id, {
          name: assetForm.name,
          value: parseFloat(assetForm.value),
          currency: assetForm.currency,
          note: assetForm.note || undefined,
        });
      } else {
        await upsertCategoryAsset(selectedId, {
          name: assetForm.name,
          value: parseFloat(assetForm.value),
          currency: assetForm.currency,
          note: assetForm.note || undefined,
        });
      }
      setAssetForm({ name: "", value: "", currency: "CNY", note: "" });
      setEditingAsset(null);
      await loadAssets(selectedId);
      await loadCategories();
      onSuccess();
    } catch (err) {
      alert(err instanceof Error ? err.message : "保存失败");
    } finally {
      setLoading(false);
    }
  };

  const startEdit = (asset: ManualAsset) => {
    setEditingAsset(asset);
    setAssetForm({
      name: asset.name,
      value: asset.value,
      currency: asset.currency,
      note: asset.note || "",
    });
  };

  const cancelEdit = () => {
    setEditingAsset(null);
    setAssetForm({ name: "", value: "", currency: "CNY", note: "" });
  };

  if (!open) {
    if (hideTrigger) return null;
    return (
      <button
        onClick={() => setOpen(true)}
        className="flex items-center gap-2 px-4 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 transition-colors text-sm font-medium"
      >
        <FolderPlus className="w-4 h-4" />
        管理自定义类目
      </button>
    );
  }

  const selectedCategory = categories.find((c) => c.id === selectedId);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="bg-white rounded-2xl shadow-xl w-full max-w-3xl max-h-[90vh] overflow-hidden flex flex-col">
        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100">
          <h2 className="text-lg font-semibold text-gray-900">自定义类目管理</h2>
          <button onClick={() => setOpen(false)} className="p-1 hover:bg-gray-100 rounded-lg">
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        <div className="flex flex-1 overflow-hidden">
          {/* 左侧类目列表 */}
          <div className="w-56 border-r border-gray-100 flex flex-col">
            <div className="p-3 border-b border-gray-50">
              <div className="flex gap-2">
                <input
                  type="text"
                  value={newCategoryName}
                  onChange={(e) => setNewCategoryName(e.target.value)}
                  placeholder="新类目名称"
                  className="flex-1 rounded-lg border-gray-300 text-sm"
                  onKeyDown={(e) => e.key === "Enter" && handleCreateCategory()}
                />
                <button
                  onClick={handleCreateCategory}
                  disabled={loading}
                  className="p-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50"
                >
                  <Plus className="w-4 h-4" />
                </button>
              </div>
            </div>
            <div className="flex-1 overflow-y-auto p-2 space-y-1">
              {categories.length === 0 && (
                <p className="text-xs text-gray-400 text-center py-4">暂无类目，请先创建</p>
              )}
              {categories.map((cat) => (
                <div
                  key={cat.id}
                  className={`group flex items-center justify-between px-3 py-2 rounded-lg cursor-pointer text-sm ${
                    selectedId === cat.id
                      ? "bg-primary-50 text-primary-700 font-medium"
                      : "hover:bg-gray-50 text-gray-700"
                  }`}
                  onClick={() => { setSelectedId(cat.id); cancelEdit(); }}
                >
                  <div>
                    <p>{cat.name}</p>
                    <p className="text-xs text-gray-400">{cat.asset_count} 项资产</p>
                  </div>
                  <button
                    onClick={(e) => { e.stopPropagation(); handleDeleteCategory(cat.id); }}
                    className="opacity-0 group-hover:opacity-100 p-1 hover:bg-red-50 rounded"
                  >
                    <Trash2 className="w-3.5 h-3.5 text-red-400" />
                  </button>
                </div>
              ))}
            </div>
          </div>

          {/* 右侧资产详情 */}
          <div className="flex-1 overflow-y-auto p-6">
            {!selectedCategory ? (
              <p className="text-gray-400 text-sm text-center py-12">请选择或创建一个类目</p>
            ) : (
              <>
                <div className="mb-6">
                  <h3 className="text-base font-semibold text-gray-900">{selectedCategory.name}</h3>
                  {selectedCategory.total_eur && (
                    <p className="text-sm text-gray-500 mt-1">
                      合计 {formatCurrency(selectedCategory.total_eur, "EUR")}
                      {" · "}
                      ≈ {formatCurrency(selectedCategory.total_cny || "0", "CNY")}
                    </p>
                  )}
                </div>

                {/* 资产列表 */}
                {assets.length > 0 && (
                  <div className="mb-6 space-y-2">
                    {assets.map((asset) => (
                      <div
                        key={asset.id}
                        className="flex items-center justify-between px-4 py-3 bg-gray-50 rounded-lg"
                      >
                        <div>
                          <p className="text-sm font-medium text-gray-900">{asset.name}</p>
                          <p className="text-xs text-gray-400">
                            更新于 {formatDate(asset.recorded_at)}
                          </p>
                        </div>
                        <div className="flex items-center gap-3">
                          <span className="text-sm font-semibold text-gray-900">
                            {formatCurrency(asset.value, asset.currency)}
                          </span>
                          <button
                            onClick={() => startEdit(asset)}
                            className="p-1.5 hover:bg-white rounded-lg"
                          >
                            <Pencil className="w-3.5 h-3.5 text-gray-400" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* 录入/编辑表单 */}
                <form onSubmit={handleSaveAsset} className="space-y-3">
                  <p className="text-sm font-medium text-gray-700">
                    {editingAsset ? "更新资产" : "添加资产"}
                  </p>
                  <div className="grid grid-cols-2 gap-3">
                    <input
                      type="text"
                      required
                      value={assetForm.name}
                      onChange={(e) => setAssetForm({ ...assetForm, name: e.target.value })}
                      placeholder="资产名称，如：储蓄卡"
                      className="rounded-lg border-gray-300 text-sm"
                    />
                    <input
                      type="number"
                      required
                      step="0.01"
                      min="0"
                      value={assetForm.value}
                      onChange={(e) => setAssetForm({ ...assetForm, value: e.target.value })}
                      placeholder="金额"
                      className="rounded-lg border-gray-300 text-sm"
                    />
                    <select
                      value={assetForm.currency}
                      onChange={(e) => setAssetForm({ ...assetForm, currency: e.target.value })}
                      className="rounded-lg border-gray-300 text-sm"
                    >
                      <option value="CNY">CNY 人民币</option>
                      <option value="EUR">EUR 欧元</option>
                      <option value="USD">USD 美元</option>
                    </select>
                    <input
                      type="text"
                      value={assetForm.note}
                      onChange={(e) => setAssetForm({ ...assetForm, note: e.target.value })}
                      placeholder="备注（可选）"
                      className="rounded-lg border-gray-300 text-sm"
                    />
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="submit"
                      disabled={loading}
                      className="px-4 py-2 bg-primary-600 text-white rounded-lg text-sm font-medium disabled:opacity-50"
                    >
                      {loading ? "保存中..." : editingAsset ? "更新" : "添加"}
                    </button>
                    {editingAsset && (
                      <button
                        type="button"
                        onClick={cancelEdit}
                        className="px-4 py-2 bg-gray-100 text-gray-700 rounded-lg text-sm"
                      >
                        取消编辑
                      </button>
                    )}
                  </div>
                </form>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
