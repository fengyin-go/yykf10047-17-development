<template>
  <section class="delivery-block" data-testid="review-delivery">
    <header class="delivery-head">
      <div>
        <h3>评审资料包</h3>
        <p class="page-desc">按同次送审勾选评审意见生成资料包；目录、稿件与意见必须对应同一批次。</p>
      </div>
      <button class="btn primary" data-testid="open-packet" type="button" @click="openPack">
        生成资料包
      </button>
    </header>

    <p v-if="panelError" class="error-text" data-testid="delivery-error">{{ panelError }}</p>
    <p v-if="notice" class="notice-text" data-testid="delivery-notice">{{ notice }}</p>

    <div v-if="!packets.length" class="empty-state">尚无评审资料包</div>
    <article v-for="packet in packets" :key="packet.id" class="packet-card" :data-testid="`packet-${packet.id}`">
      <div class="packet-line">
        <strong>{{ packet.packet_no }}</strong>
        <span class="badge" :data-status="packet.status">{{ packet.status }}</span>
        <span class="muted">批次 {{ packet.submission }} · 稿件 {{ packet.manuscript }} · 第 {{ packet.version }} 版</span>
      </div>
      <p class="packet-meta">
        清册签号：{{ packet.sign_numbers.join('、') || '—' }}
        <span v-if="packet.receipt_no"> · 回执 {{ packet.receipt_no }}（{{ packet.receipt_status }}）</span>
        <span v-if="packet.downloads.length"> · 已下载 {{ packet.downloads.map(item => item.签号 + '·' + item.页).join('，') }}</span>
      </p>
      <p v-if="packet.revision_source.length" class="packet-meta" data-testid="revision-source">
        修订来源：{{ packet.revision_source.map(item => `意见${item.意见id} ${item.修订来源}`).join('；') }}
      </p>
      <div class="packet-actions">
        <button class="btn" type="button" :data-testid="`packet-${packet.id}-manifest`" @click="openManifest(packet)">
          查看目录
        </button>
        <button class="btn" type="button" :data-testid="`packet-${packet.id}-download-all`" @click="download(packet, null, '全部')">
          下载整包
        </button>
        <button
          v-for="sign in packet.sign_numbers"
          :key="sign"
          class="btn"
          type="button"
          :data-testid="`packet-${packet.id}-download-${sign}`"
          @click="download(packet, sign, '全部')"
        >
          下载 {{ sign }}
        </button>
        <button
          v-if="packet.status !== '已撤回'"
          class="btn ghost"
          type="button"
          :data-testid="`packet-${packet.id}-withdraw`"
          @click="withdraw(packet)"
        >
          撤回资料包
        </button>
      </div>
    </article>

    <div v-if="showPack" class="modal-backdrop" data-testid="packet-modal">
      <form class="modal" @submit.prevent="submitPack">
        <h3>按同次送审生成评审资料包</h3>
        <label class="create-field">
          <span>送审批次</span>
          <select v-model="packSubmission" data-testid="pack-submission">
            <option value="">请选择批次</option>
            <option v-for="round in rounds" :key="round" :value="round">{{ round }}</option>
          </select>
        </label>
        <label class="create-field">
          <span>稿件</span>
          <input v-model="packManuscript" data-testid="pack-manuscript" placeholder="稿件编号或名称" />
        </label>
        <div class="create-field">
          <span>本次送审的评审意见（按清册签号排列）</span>
          <p v-if="!candidateOpinions.length" class="muted">该批次暂无可选意见</p>
          <label v-for="item in candidateOpinions" :key="item.id" class="pack-option">
            <input
              v-model="selectedOpinions"
              type="checkbox"
              :value="Number(item.id)"
              :data-testid="`pack-opinion-${item.id}`"
            />
            {{ item.评审编号 }} · {{ item.评审意见 || '（缺正文）' }}
            <span v-if="item.status === '已撤回'" class="error-text">已撤回</span>
          </label>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" @click="showPack = false">取消</button>
          <button class="btn primary" data-testid="submit-packet" type="submit" :disabled="packing">
            {{ packing ? '打包中…' : '生成资料包' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="manifest" class="modal-backdrop" data-testid="manifest-modal">
      <div class="modal wide">
        <h3>{{ manifest.packet_no }} 清册</h3>
        <p class="muted">
          批次 {{ manifest.submission }} · 稿件 {{ manifest.manuscript }} ·
          正文 {{ manifest.checked.正文 }}/{{ manifest.entries.length }} ·
          落款 {{ manifest.checked.落款 }}/{{ manifest.entries.length }} ·
          编号 {{ manifest.checked.编号 }}/{{ manifest.entries.length }}
        </p>
        <div class="table-scroll"><table class="data-table">
          <thead>
            <tr><th>签号</th><th>稿件</th><th>评审编号</th><th>正文</th><th>落款</th><th>编号核对</th><th>修订来源</th></tr>
          </thead>
          <tbody>
            <tr v-for="entry in manifest.entries" :key="entry.签号" :data-testid="`manifest-row-${entry.签号}`">
              <td>{{ entry.签号 }}</td>
              <td>{{ entry.稿件 }}</td>
              <td>{{ entry.评审编号 }}</td>
              <td>{{ entry.正文 }}</td>
              <td>{{ entry.落款 }}</td>
              <td>{{ entry.编号核对 }}</td>
              <td>{{ entry.修订来源 || '—' }}</td>
            </tr>
          </tbody>
        </table></div>
        <pre class="file-preview" data-testid="manifest-file">{{ manifest.file }}</pre>
        <div class="page-actions">
          <button class="btn" type="button" @click="manifest = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'

import {
  createPacket, downloadDelivery, getPacket, listPackets, runPacketAction,
} from '@/api/backend-service'
import type { EntryRow, PacketManifest, PacketSummary } from '@/data/types'

const props = defineProps<{ rows: EntryRow[] }>()
const emit = defineEmits<{ (event: 'changed'): void }>()

const packets = ref<PacketSummary[]>([])
const panelError = ref('')
const notice = ref('')
const showPack = ref(false)
const packing = ref(false)
const packSubmission = ref('')
const packManuscript = ref('')
const selectedOpinions = ref<number[]>([])
const manifest = ref<PacketManifest | null>(null)

const rounds = computed(() => {
  const values = new Set<string>()
  for (const row of props.rows) {
    if (row.送审批次) values.add(String(row.送审批次))
  }
  return [...values]
})

const candidateOpinions = computed(() =>
  props.rows.filter((row) => String(row.送审批次 || '') === packSubmission.value),
)

async function refresh() {
  panelError.value = ''
  try {
    packets.value = await listPackets()
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '资料包读取失败'
  }
}

function openPack() {
  showPack.value = true
  panelError.value = ''
  if (!packSubmission.value && rounds.value.length) packSubmission.value = rounds.value[0]
  const first = candidateOpinions.value[0]
  if (first?.稿件) packManuscript.value = String(first.稿件)
}

async function submitPack() {
  packing.value = true
  panelError.value = ''
  try {
    const selected = candidateOpinions.value.find(
      (row) => Number(row.id) === selectedOpinions.value[0],
    )
    const manuscript = packManuscript.value || String(selected?.稿件 ?? '')
    const result = await createPacket(packSubmission.value, manuscript, selectedOpinions.value)
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    showPack.value = false
    selectedOpinions.value = []
    await refresh()
    emit('changed')
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '打包失败'
  } finally {
    packing.value = false
  }
}

async function openManifest(packet: PacketSummary) {
  panelError.value = ''
  try {
    manifest.value = await getPacket(packet.id)
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '目录读取失败'
  }
}

async function download(packet: PacketSummary, signNo: string | null, page: string) {
  panelError.value = ''
  try {
    await downloadDelivery(packet.id, signNo, page)
    await refresh()
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '下载失败'
  }
}

async function withdraw(packet: PacketSummary) {
  panelError.value = ''
  try {
    const result = await runPacketAction(packet.id, '撤回资料包')
    if (!result.ok) throw new Error(result.message)
    notice.value = result.message
    await refresh()
    emit('changed')
  } catch (error) {
    panelError.value = error instanceof Error ? error.message : '撤回失败'
  }
}

defineExpose({ refresh })
refresh()
</script>
