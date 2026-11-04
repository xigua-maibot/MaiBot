/**
 * 一键批量添加模型对话框：选择供应商后拉取其全部可用模型并批量写入模型列表。
 * 已添加过的模型标识符由调用方在确认前过滤。
 */
import { useCallback, useState } from 'react'
import { Loader2 } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import {
  Dialog,
  DialogBody,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Label } from '@/components/ui/label'
import { ScrollArea } from '@/components/ui/scroll-area'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { fetchProviderModels, type ModelListItem } from '@/lib/config-api'

interface BulkAddModelsDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** 可选的模型供应商列表 */
  providers: { name: string }[]
  /** 当前已选中的供应商筛选（若有），作为默认选项 */
  defaultProvider?: string
  /** 确认添加：传入供应商、模型类型与拉取到的模型列表 */
  onConfirm: (providerName: string, modelType: 'llm' | 'embedding', models: ModelListItem[]) => void
}

export function BulkAddModelsDialog({
  open,
  onOpenChange,
  providers,
  defaultProvider,
  onConfirm,
}: BulkAddModelsDialogProps) {
  const [providerName, setProviderName] = useState(defaultProvider ?? '')
  const [modelType, setModelType] = useState<'llm' | 'embedding'>('llm')
  const [fetching, setFetching] = useState(false)
  const [fetchError, setFetchError] = useState<string | null>(null)
  const [availableModels, setAvailableModels] = useState<ModelListItem[]>([])
  const [fetchedProvider, setFetchedProvider] = useState('')
  /** 勾选的模型标识符集合；拉取成功后默认全选 */
  const [selected, setSelected] = useState<Set<string>>(new Set())

  const handleFetch = useCallback(async () => {
    if (!providerName) return
    setFetching(true)
    setFetchError(null)
    setAvailableModels([])
    try {
      // 统一走 openai 解析器；/model/list 端点会按供应商配置的端点与鉴权拉取
      const models = await fetchProviderModels(providerName, 'openai', '/models')
      setAvailableModels(models)
      setFetchedProvider(providerName)
      // 默认全选本次拉取到的模型
      setSelected(new Set(models.map((m) => m.id)))
    } catch (error) {
      setFetchError((error as Error).message || '获取模型列表失败')
    } finally {
      setFetching(false)
    }
  }, [providerName])

  /** 切换单个模型的勾选状态 */
  const toggleModel = useCallback((id: string, checked: boolean) => {
    setSelected((prev) => {
      const next = new Set(prev)
      if (checked) {
        next.add(id)
      } else {
        next.delete(id)
      }
      return next
    })
  }, [])

  /** 全选 / 全不选切换 */
  const toggleAll = useCallback((checked: boolean) => {
    setSelected(checked ? new Set(availableModels.map((m) => m.id)) : new Set())
  }, [availableModels])

  const selectedCount = availableModels.filter((m) => selected.has(m.id)).length
  const allSelected = availableModels.length > 0 && selectedCount === availableModels.length

  const handleConfirm = useCallback(() => {
    if (!fetchedProvider || selectedCount === 0) return
    // 只提交勾选中的模型，未勾选的跳过
    const picked = availableModels.filter((m) => selected.has(m.id))
    onConfirm(fetchedProvider, modelType, picked)
  }, [availableModels, fetchedProvider, modelType, onConfirm, selected, selectedCount])

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:[--dialog-width:32rem]" aria-describedby={undefined}>
        <DialogHeader>
          <DialogTitle>一键添加厂商全部模型</DialogTitle>
          <DialogDescription>
            拉取供应商的可用模型列表，勾选需要的模型批量加入，已添加过的模型会自动跳过。
          </DialogDescription>
        </DialogHeader>

        <DialogBody>
          <div className="grid gap-4">
            <div className="grid gap-2">
              <Label>模型供应商 *</Label>
              <Select
                value={providerName}
                onValueChange={(value) => {
                  setProviderName(value)
                  setAvailableModels([])
                  setFetchedProvider('')
                  setFetchError(null)
                }}
              >
                <SelectTrigger className="w-full">
                  <SelectValue placeholder="选择供应商" />
                </SelectTrigger>
                <SelectContent>
                  {providers.map((provider) => (
                    <SelectItem key={provider.name} value={provider.name}>
                      {provider.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="grid gap-2">
              <Label>模型类型</Label>
              <Select value={modelType} onValueChange={(value) => setModelType(value as 'llm' | 'embedding')}>
                <SelectTrigger className="w-full">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="llm">LLM 模型</SelectItem>
                  <SelectItem value="embedding">嵌入模型</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="grid gap-2">
              <div className="flex items-center justify-between">
                <Label>可用模型</Label>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleFetch}
                  disabled={!providerName || fetching}
                >
                  {fetching ? (
                    <>
                      <Loader2 className="mr-1 h-3 w-3 animate-spin" />
                      获取中...
                    </>
                  ) : (
                    '获取模型列表'
                  )}
                </Button>
              </div>
              {fetchError && (
                <p role="alert" className="text-xs text-destructive">{fetchError}</p>
              )}
              {availableModels.length > 0 ? (
                <div className="space-y-1">
                  {/* 全选开关 */}
                  <label className="flex cursor-pointer items-center gap-2 rounded-md px-1 py-1 text-xs font-medium hover:bg-accent/50">
                    <Checkbox
                      checked={allSelected}
                      onCheckedChange={(checked) => toggleAll(checked === true)}
                      aria-label="全选模型"
                    />
                    全选（已选 {selectedCount}/{availableModels.length}）
                  </label>
                  <ScrollArea className="h-40 rounded-md border p-2">
                    <div className="space-y-1">
                      {availableModels.map((model) => (
                        <label
                          key={model.id}
                          className="flex cursor-pointer items-center gap-2 rounded-md px-1 py-0.5 hover:bg-accent/50"
                        >
                          <Checkbox
                            checked={selected.has(model.id)}
                            onCheckedChange={(checked) => toggleModel(model.id, checked === true)}
                            aria-label={`选择模型 ${model.id}`}
                          />
                          <span className="truncate text-xs text-muted-foreground" title={model.id}>
                            {model.id}
                          </span>
                        </label>
                      ))}
                    </div>
                  </ScrollArea>
                </div>
              ) : (
                !fetching && !fetchError && (
                  <p className="text-xs text-muted-foreground">选择供应商后点击「获取模型列表」预览可用模型。</p>
                )
              )}
            </div>
          </div>
        </DialogBody>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            取消
          </Button>
          <Button onClick={handleConfirm} disabled={selectedCount === 0}>
            添加（{selectedCount}/{availableModels.length} 个）
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
