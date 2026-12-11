<template>
  <el-dialog
    v-model="dialogVisible"
    title="上传文件"
    width="600px"
    :close-on-click-modal="!uploading"
    :close-on-press-escape="!uploading"
    :show-close="!uploading"
    @closed="clearFiles"
  >
    <el-upload
      class="upload-demo"
      drag
      :disabled="uploading"
      v-model:file-list="fileList"
      multiple
      :auto-upload="false"
    >
      <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
      <div class="el-upload__text">
        将文件拖到此处，或<em>点击上传</em>
      </div>
    </el-upload>

    <template #footer>
      <el-button :disabled="uploading" @click="dialogVisible = false">关闭</el-button>
      <el-button
        type="primary"
        :loading="uploading"
        @click="handleUpload"
      >
        {{ uploading ? '上传中...' : '开始上传' }}
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, computed } from 'vue'
import { ElMessage } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import type { UploadUserFile } from 'element-plus'
import { uploadFile } from '@/api/upload'

interface Props {
  visible: boolean
  currentPath: string
}

interface Emits {
  (e: 'update:visible', value: boolean): void
  (e: 'success'): void
}

const props = defineProps<Props>()
const emit = defineEmits<Emits>()

const fileList = ref<UploadUserFile[]>([])
const uploading = ref(false)

const dialogVisible = computed({
  get: () => props.visible,
  set: (value) => emit('update:visible', value)
})

const handleUpload = async () => {
  if (uploading.value) return
  const pendingFiles = fileList.value.filter(file => file.raw && file.status !== 'success')
  if (!pendingFiles.length) {
    ElMessage.warning('请选择要上传的文件')
    return
  }

  uploading.value = true
  const destination = props.currentPath
  let uploaded = 0
  try {
    for (const file of pendingFiles) {
      if (!file.raw) continue

      file.status = 'uploading'
      file.percentage = 0
      try {
        await uploadFile(file.raw, destination, percent => {
          file.percentage = percent
        })
        file.status = 'success'
        uploaded++
      } catch {
        file.status = 'fail'
      }
    }
  } finally {
    uploading.value = false
  }

  if (uploaded) emit('success')
  if (uploaded === pendingFiles.length) {
    ElMessage.success('所有文件上传完成')
    dialogVisible.value = false
  }
}

const clearFiles = () => {
  fileList.value = []
}
</script>

<style scoped>
.upload-demo {
  width: 100%;
}

.el-icon--upload {
  font-size: 67px;
  color: #409EFF;
  margin: 20px 0;
}

.el-upload__text {
  font-size: 14px;
  color: #606266;
}

.el-upload__text em {
  color: #409EFF;
  font-style: normal;
}

</style>
