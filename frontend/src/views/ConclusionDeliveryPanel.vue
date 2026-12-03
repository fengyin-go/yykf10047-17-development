<template>
  <section class="delivery-block" data-testid="conclusion-delivery">
    <header class="delivery-head">
      <div>
        <h3>实验结论待审清单</h3>
        <p class="page-desc">凭交付文件核对结论；资料包撤回或正文欠收时不可审核通过。</p>
      </div>
      <button class="btn" data-testid="pending-refresh" type="button" @click="refresh">刷新清单</button>
    </header>

    <p v-if="panelError" class="error-text" data-testid="pending-error">{{ panelError }}</p>
    <p v-if="notice" class="notice-text" data-testid="pending-notice">{{ notice }}</p>

    <div v-if="!items.length" class="empty-state">暂无待审结论</div>
    <div v-else class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>结论编号</th><th>送审批次</th><th>资料包</th><th>资料签收</th>
          <th>欠正文</th><th>原稿处置</th><th>补件状态</th><th>可审核</th><th>核对</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in items" :key="item.id" :data-testid="`pending-${item.id}`" :data-auditable="item.可审核">
          <td>{{ item.结论编号 }}</td>
          <td>{{ item.送审批次 || '—' }}</td>
          <td>{{ item.资料包 || '—' }} <span class="muted">（{{ item.资料包状态 || '无' }}）</span></td>
          <td>{{ item.资料签收 }}</td>
          <td>{{ item.欠正文 || '—' }}</td>
          <td>{{ item.原稿处置 || '—' }}</td>
          <td>{{ item.补件状态 || '—' }}</td>
          <td :class="item.可审核 ? 'ok-text' : 'error-text'">
            {{ item.可审核 ? '可审核' : item.不可审核原因 }}
          </td>
          <td class="packet-actions">
            <button
              v-if="item.资料包"
              class="link"
              type="button"
              :data-testid="`pending-${item.id}-packet`"
              @click="openPacket(item)"
            >
              签收核对
            </button>
            <button
              v-if="receiptFor(item)"
              class="link"
              type="button"
              :data-testid="`pending-${item.id}-receipt`"
              @click="openReceipt(receiptFor(item)!)"
            >
              查看回执
            </button>
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="activePacket" class="modal-backdrop" data-testid="sign-modal">
      <div class="modal wide">
        <h3>{{ activePacket.packet_no }} 签收核对</h3>
        <p class="muted">
          按清册签号核对正文、落款和编号；缺正文的证据不能记成完整接收。
          <span v-if="activePacket.status === '已撤回'" class="error-text">该资料包已撤回，不能作为通过依据。</span>
        </p>
        <div class="table-scroll"><table class="data-table">
          <thead>
            <tr>
              <th>签号</th><th>稿件</th><th>评审编号</th><th>正文</th><th>落款</th><th>编号</th>
              <th>实际领到</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="entry in activePacket.entries" :key="entry.签号" :data-testid="`sign-row-${entry.签号}`">
              <td>{{ entry.签号 }}</td>
              <td>{{ entry.稿件 }}</td>
              <td>{{ entry.评审编号 }}</td>
              <td>{{ entry.正文 }}</td>
              <td>{{ entry.落款 }}</td>
              <td>{{ entry.编号核对 }}</td>
              <td class="sign-checks">
                <label><input v-model="received[entry.签号].正文" type="checkbox" />正文</label>
                <label><input v-model="received[entry.签号].落款" type="checkbox" />落款</label>
                <label><input v-model="received[entry.签号].编号" type="checkbox" />编号</label>
              </td>
            </tr>
          </tbody>
        </table></div>
        <p v-if="previewOwed.length" class="error-text" data-testid="sign-preview-owed">
          按当前勾选，仍欠：{{ previewOwed.join('、') }}；只能记为部分接收。
        </p>
        <div class="page-actions">
          <button class="btn" type="button" @click="activePacket = null">取消</button>
          <button class="btn" type="button" data-testid="sign-return" @click="submitSign('退件')">
            退件
          </button>
          <button
            class="btn primary"
            type="button"
            data-testid="sign-submit"
            :disabled="submitting || activePacket.status === '已撤回'"
            @click="submitSign('签收')"
          >
            {{ submitting ? '提交中…' : '确认签收' }}
          </button>
        </div>
      </div>
    </div>

    <div v-if="activeReceipt" class="packet-card" data-testid="receipt-card">
      <div class="packet-line">
        <strong>{{ activeReceipt.receipt_no }}</strong>
        <span class="badge" :data-status="activeReceipt.status">{{ activeReceipt.status }}</span>
        <span class="muted">资料包 {{ activeReceipt.packet_no }} · 稿件 {{ activeReceipt.manuscript }}</span>
      </div>
      <p class="packet-meta">
        原稿处置 {{ activeReceipt.原稿处置 }} · 补件状态 {{ activeReceipt.补件状态 }} ·
        欠正文 {{ activeReceipt.欠正文.join('、') || '无' }}
      </p>
      <p class="packet-meta">校验码 <code data-testid="receipt-digest">{{ activeReceipt.digest }}</code></p>
      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr><th>签号</th><th>稿件</th><th>评审编号</th><th>收到正文</th><th>收到落款</th><th>收到编号</th><th>修订来源</th></tr>
        </thead>
        <tbody>
          <tr v-for="entry in activeReceipt.entries" :key="entry.签号">
            <td>{{ entry.签号 }}</td>
            <td>{{ entry.稿件 }}</td>
            <td>{{ entry.评审编号 }}</td>
            <td>{{ entry.收到正文 ? '是' : '否' }}</td>
            <td>{{ entry.收到落款 ? '是' : '否' }}</td>
            <td>{{ entry.收到编号 ? '是' : '否' }}</td>
            <td>{{ entry.修订来源 || '—' }}</td>
          </tr>
        </tbody>
      </table></div>
      <div class="packet-actions">
        <button class="btn" type="button" data-testid="receipt-download" @click="download(activeReceipt)">
          凭旧回执下载封存资料
        </button>
        <button
          v-if="activeReceipt.status !== '完整接收'"
          class="btn"
          type="button"
          data-testid="receipt-supplement"
          @click="supplement(activeReceipt)"
        >
          补件（重新领到正文）
        </button>
        <button class="btn ghost" type="button" data-testid="receipt-return" @click="returnReceipt(activeReceipt)">
          退件
        </button>
        <button class="btn ghost" type="button" @click="activeReceipt = null">关闭</button>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue'

import {
  downloadReceipt, getPacket, getReceipt, listReceipts,
  loadPendingConclusions, runReceiptAction, signPacket,
} from '@/api/backend-service'
import type { PacketManifest, PendingConclusion, Receipt } from '@/data/types'

const emit = defineEmits<{ (event: 'changed'): void }>()

const items = ref<PendingConclusion[]>([])
const receipts = ref<Receipt[]>([])
const panelError = ref('')
const notice = ref('')
const activePacket = ref<PacketManifest | null>(null)
const activePacketId = ref(0)
const activeReceipt = ref<Receipt | null>(null)
const submitting = ref(false)
const received = reactive<Record<string, { 正文: boolean; 落款: boolean; 编号: boolean }>>({})

const previewOwed = computed(() => {
  if (!activePacket.value) return []
  return activePacket.value.entries
    .filter((entry) => {
      const claim = received[entry.签号]
      if (!claim) return true
      return !(claim.正文 && entry.正文 === '有' && claim.落款 && entry.落款 === '有' && claim.编号 && entry.编号核对 === '一致')
    })
    .map((entry) => entry.签号)
})

function receiptFor(item: PendingConclusion): Receipt | undefined {
  return receipts.value.find((row) => row.receipt_no === item.回执)
}

async function refresh() {
  panelError.value = ''
  try {
    const [list, receiptRows] = await Promise.all([loadPendingConclusions(), listReceipts()])
    items.value = list
    receipts.value = receiptRows
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '待审清单读取失败'
  }
}

async function openPacket(item: PendingConclusion) {
  panelError.value = ''
  try {
    if (!item.资料包id) throw new Error('该结论还没有资料包')
    const detail = await getPacket(item.资料包id)
    activePacket.value = detail
    activePacketId.value = item.资料包id
    for (const entry of detail.entries) {
      // 勾选只反映该签号在这份目录里确实有的页面，缺正文不会默认勾成已收。
      received[entry.签号] = {
        正文: entry.正文 === '有',
        落款: entry.落款 === '有',
        编号: entry.编号核对 === '一致',
      }
    }
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '资料包读取失败'
  }
}

async function submitSign(action: '签收' | '退件') {
  if (!activePacket.value) return
  submitting.value = true
  panelError.value = ''
  try {
    if (!activePacketId.value) throw new Error('未找到该资料包')
    const claims = activePacket.value.entries.map((entry) => ({
      签号: entry.签号,
      ...(received[entry.签号] ?? { 正文: false, 落款: false, 编号: false }),
    }))
    const result = await signPacket(activePacketId.value, claims, action)
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    activePacket.value = null
    await refresh()
    emit('changed')
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '签收失败'
  } finally {
    submitting.value = false
  }
}

async function supplement(receipt: Receipt) {
  panelError.value = ''
  try {
    const claims = receipt.entries
      .filter((entry) => !entry.收到正文 && entry.正文可接收)
      .map((entry) => ({ 签号: entry.签号, 正文: true, 落款: entry.收到落款, 编号: entry.收到编号 }))
    const result = await runReceiptAction(receipt.id, '补件', claims)
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    activeReceipt.value = await getReceipt(receipt.id)
    await refresh()
    emit('changed')
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '补件失败'
  }
}

async function returnReceipt(receipt: Receipt) {
  panelError.value = ''
  try {
    const result = await runReceiptAction(receipt.id, '退件')
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    activeReceipt.value = await getReceipt(receipt.id)
    await refresh()
    emit('changed')
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '退件失败'
  }
}

async function download(receipt: Receipt) {
  panelError.value = ''
  try {
    await downloadReceipt(receipt.id)
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '下载失败'
  }
}

function openReceipt(receipt: Receipt) {
  activeReceipt.value = receipt
}

defineExpose({ refresh, openReceipt })
refresh()
</script>
