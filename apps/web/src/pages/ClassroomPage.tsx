import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Empty,
  Input,
  Modal,
  Progress,
  Select,
  Space,
  Spin,
  Tag,
} from 'antd';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  getStagedMaterials,
  hubRequest,
  removeStagedMaterial,
  type StagedTeachingMaterial,
} from '../api/classroom';
import { query } from '../api/research';
import InAppFileViewer, { type PreviewPayload } from '../components/InAppFileViewer';
import { useIdentity } from '../identity';
import './classroom-hub.css';

interface ClassSummary {
  id: string;
  teacher_id: string;
  teacher_name: string;
  title: string;
  code: string;
  established_on: string;
  description: string;
  member_count: number;
  resource_count: number;
  pack_count: number;
  message_count: number;
}

interface RosterMember {
  id: string;
  display_name: string;
  username?: string;
  phone?: string;
  email?: string;
}

interface InviteRecord {
  id: string;
  class_id?: string;
  class_title?: string;
  class_code?: string;
  teacher_name?: string;
  established_on?: string;
  class_description?: string;
  student_id?: string;
  student_name?: string;
  phone?: string;
  email?: string;
  note: string;
  status: string;
  created_at: string;
}

interface StudentCandidate {
  id: string;
  display_name: string;
  username: string;
  phone: string;
  email: string;
  is_member: boolean;
  invite_status: string;
}

interface ResourceSummary {
  id: string;
  class_id: string;
  uploader_id: string;
  uploader_name: string;
  title: string;
  description: string;
  kind: 'ppt' | 'word' | 'pdf' | 'ai_ppt' | 'text';
  filename: string;
  format: string;
  unit_count: number;
  created_at: string;
}

interface ResourceDetail extends ResourceSummary {
  preview_payload: PreviewPayload;
}

interface ChatMessage {
  id: string;
  class_id: string;
  sender_id: string;
  sender_name: string;
  sender_role: string;
  recipient_id: string | null;
  recipient_name: string | null;
  content: string;
  msg_type: string;
  edited_at: string | null;
  created_at: string;
}

type TaskItemKind = 'crime_read' | 'case_read' | 'legal_source' | 'moot_court' | 'courseware';

interface TaskItem {
  id: string;
  kind: TaskItemKind;
  title: string;
  subtitle: string;
  target_route: string;
  external_url: string;
  ref_id: string;
  meta: Record<string, unknown>;
}

interface TaskPack {
  id: string;
  class_id: string;
  teacher_id: string;
  title: string;
  description: string;
  items: TaskItem[];
  created_at: string;
  total_count: number;
  // Student fields
  completed_item_ids?: string[];
  completed_count?: number;
  progress_pct?: number;
  completed_all?: boolean;
  feedback_sent?: boolean;
  // Teacher fields
  member_count?: number;
  completed_student_count?: number;
  avg_progress_pct?: number;
}

interface PackStatStudent {
  student_id: string;
  display_name: string;
  completed_count: number;
  total_count: number;
  progress_pct: number;
  completed_all: boolean;
  feedback_sent: boolean;
  updated_at: string | null;
}

interface PackStatEntry {
  pack_id: string;
  title: string;
  description: string;
  total_items: number;
  total_students: number;
  completed_students: number;
  completion_rate: number;
  students: PackStatStudent[];
}

interface AiPptRecord {
  id: string;
  title: string;
  status: string;
  created_at: string;
  slide_count: number;
  deck_payload: PreviewPayload & { title?: string; subtitle?: string };
}

interface CourseCatalogLite {
  chapters: {
    id: string;
    number: number;
    title: string;
    crime_groups: {
      id: string;
      title: string;
      crimes: { id: string; name: string; article_label: string }[];
    }[];
  }[];
}

interface CaseCatalogLite {
  chapters: {
    id: string;
    number: number;
    title: string;
    cases: { id: string; title: string; chapter_id: string }[];
  }[];
}

const KIND_LABELS: Record<TaskItemKind, string> = {
  crime_read: '罪名精读',
  case_read: '典案阅览',
  legal_source: '检索文献/近期案件',
  moot_court: '模拟法庭实训',
  courseware: '课堂课件阅览',
};

const RESOURCE_BADGES: Record<string, string> = {
  ppt: 'PPT课件',
  ai_ppt: 'AI教学PPT',
  word: 'Word讲义',
  pdf: 'PDF文献',
  text: '文本讲义',
};

type SubTab = 'resources' | 'packs' | 'chat' | 'stats' | 'aippt';

export default function ClassroomPage() {
  const { identity, userId } = useIdentity();
  const isTeacher = identity?.role === 'teacher';
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();

  const [classes, setClasses] = useState<ClassSummary[]>([]);
  const [cid, setCid] = useState<string>(() => searchParams.get('classId') || '');
  const [activeTab, setActiveTab] = useState<SubTab>(
    () => (searchParams.get('tab') as SubTab) || 'resources',
  );

  // Class overview state
  const [roomDetail, setRoomDetail] = useState<ClassSummary | null>(null);
  const [members, setMembers] = useState<RosterMember[]>([]);
  const [classInvites, setClassInvites] = useState<InviteRecord[]>([]);
  const [resources, setResources] = useState<ResourceSummary[]>([]);
  const [myInvites, setMyInvites] = useState<InviteRecord[]>([]);

  // Active in-page viewer resource
  const [viewingResource, setViewingResource] = useState<ResourceDetail | null>(null);
  const [viewerLoading, setViewerLoading] = useState(false);

  // Messages, Task Packs, Stats, AI PPTs
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [taskPacks, setTaskPacks] = useState<TaskPack[]>([]);
  const [packStats, setPackStats] = useState<PackStatEntry[]>([]);
  const [aiPpts, setAiPpts] = useState<AiPptRecord[]>([]);
  const [previewAiPpt, setPreviewAiPpt] = useState<AiPptRecord | null>(null);

  // Course & Case catalogs for teacher task-pack composer and AI PPT generator
  const [courseCatalog, setCourseCatalog] = useState<CourseCatalogLite | null>(null);
  const [caseCatalog, setCaseCatalog] = useState<CaseCatalogLite | null>(null);
  const [stagedTray, setStagedTray] = useState<StagedTeachingMaterial[]>(() => getStagedMaterials());

  // Alerts & notifications
  const [bannerMsg, setBannerMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  // Modals: Class CRUD
  const [classModalOpen, setClassModalOpen] = useState(false);
  const [editingClass, setEditingClass] = useState<ClassSummary | null>(null);
  const [clsTitle, setClsTitle] = useState('');
  const [clsDate, setClsDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [clsDesc, setClsDesc] = useState('');
  const [clsSaving, setClsSaving] = useState(false);

  // Student join by code
  const [joinCode, setJoinCode] = useState('');
  const [joiningCode, setJoiningCode] = useState(false);

  // Teacher Invite Students Modal
  const [inviteModalOpen, setInviteModalOpen] = useState(false);
  const [candidateQuery, setCandidateQuery] = useState('');
  const [candidates, setCandidates] = useState<StudentCandidate[]>([]);
  const [selectedStudentIds, setSelectedStudentIds] = useState<string[]>([]);
  const [inviteNote, setInviteNote] = useState('');
  const [inviting, setInviting] = useState(false);

  // Upload Resource Modal
  const [uploadModalOpen, setUploadModalOpen] = useState(false);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadTitle, setUploadTitle] = useState('');
  const [uploadDesc, setUploadDesc] = useState('');
  const [uploading, setUploading] = useState(false);

  // Sub-Chat state
  const [chatTargetMode, setChatTargetMode] = useState<'all' | 'selected'>('all');
  const [chatRecipientIds, setChatRecipientIds] = useState<string[]>([]);
  const [chatInput, setChatInput] = useState('');
  const [chatSending, setChatSending] = useState(false);
  const [editingMsgId, setEditingMsgId] = useState('');
  const [editingMsgContent, setEditingMsgContent] = useState('');

  // Task Pack Composer Modal
  const [packModalOpen, setPackModalOpen] = useState(false);
  const [packTitle, setPackTitle] = useState('');
  const [packDesc, setPackDesc] = useState('');
  const [draftItems, setDraftItems] = useState<TaskItem[]>([]);
  const [pickChapterId, setPickChapterId] = useState('');
  const [pickCrimeId, setPickCrimeId] = useState('');
  const [pickCaseId, setPickCaseId] = useState('');
  const [pickCaseAsMoot, setPickCaseAsMoot] = useState(false);
  const [pickResourceId, setPickResourceId] = useState('');
  const [customLinkTitle, setCustomLinkTitle] = useState('');
  const [customLinkUrl, setCustomLinkUrl] = useState('');
  const [packSaving, setPackSaving] = useState(false);

  // AI PPT Generator state
  const [pptChapterId, setPptChapterId] = useState('');
  const [pptCrimeId, setPptCrimeId] = useState('');
  const [pptTopic, setPptTopic] = useState('');
  const [pptCaseId, setPptCaseId] = useState('');
  const [pptCaseSummary, setPptCaseSummary] = useState('');
  const [pptCustomMaterial, setPptCustomMaterial] = useState('');
  const [pptSelectedTrayIds, setPptSelectedTrayIds] = useState<string[]>([]);
  const [pptGoal, setPptGoal] = useState('');
  const [pptGenerating, setPptGenerating] = useState(false);
  const [adoptingId, setAdoptingId] = useState('');

  // Sync staging tray updates
  useEffect(() => {
    const sync = () => setStagedTray(getStagedMaterials());
    window.addEventListener('staging-tray-updated', sync);
    return () => window.removeEventListener('staging-tray-updated', sync);
  }, []);

  const loadClassesAndInvites = useCallback(async () => {
    try {
      const list = await hubRequest<ClassSummary[]>('/classroom-hub/classes');
      setClasses(list);
      if (!isTeacher) {
        const invs = await hubRequest<InviteRecord[]>('/classroom-hub/my-invites');
        setMyInvites(invs);
      }
      setCid((prev) => {
        if (prev && list.some((c) => c.id === prev)) return prev;
        return list[0]?.id || '';
      });
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '读取班级信息失败');
    }
  }, [isTeacher]);

  const loadActiveClassroom = useCallback(
    async (targetCid: string) => {
      if (!targetCid) {
        setRoomDetail(null);
        setMembers([]);
        setResources([]);
        return;
      }
      try {
        const [overview, msgs, packs] = await Promise.all([
          hubRequest<{
            room: ClassSummary;
            members: RosterMember[];
            invites: InviteRecord[];
            resources: ResourceSummary[];
          }>(`/classroom-hub/classes/${targetCid}`),
          hubRequest<ChatMessage[]>(`/classroom-hub/classes/${targetCid}/messages`),
          hubRequest<TaskPack[]>(`/classroom-hub/classes/${targetCid}/task-packs`),
        ]);
        setRoomDetail(overview.room);
        setMembers(overview.members);
        setClassInvites(overview.invites);
        setResources(overview.resources);
        setMessages(msgs);
        setTaskPacks(packs);

        if (isTeacher) {
          const stats = await hubRequest<{ packs: PackStatEntry[] }>(
            `/classroom-hub/classes/${targetCid}/task-stats`,
          );
          setPackStats(stats.packs);
        }
      } catch (e) {
        setErrorMsg(e instanceof Error ? e.message : '读取课堂内容失败');
      }
    },
    [isTeacher],
  );

  useEffect(() => {
    void loadClassesAndInvites();
  }, [loadClassesAndInvites]);

  useEffect(() => {
    if (!cid) return;
    void loadActiveClassroom(cid);
    const timer = window.setInterval(() => {
      void loadActiveClassroom(cid);
    }, 8000);
    return () => window.clearInterval(timer);
  }, [cid, loadActiveClassroom]);

  // Load teacher catalogs and AI PPT list when teacher opens Task Packs or AI PPT tabs
  useEffect(() => {
    if (!isTeacher || !userId) return;
    if (!courseCatalog) {
      query<CourseCatalogLite>(userId, '/material-course')
        .then(setCourseCatalog)
        .catch(() => {});
    }
    if (!caseCatalog) {
      query<CaseCatalogLite>(userId, '/material-course/cases')
        .then(setCaseCatalog)
        .catch(() => {});
    }
    hubRequest<AiPptRecord[]>('/classroom-hub/ai-ppts')
      .then((rows) => {
        setAiPpts(rows);
        if (rows.length > 0 && !previewAiPpt) setPreviewAiPpt(rows[0]);
      })
      .catch(() => {});
  }, [isTeacher, userId, courseCatalog, caseCatalog, previewAiPpt]);

  // Open specific resource if deep-linked via ?resourceId=...
  const openResourceViewer = useCallback(async (targetCid: string, rid: string) => {
    setViewerLoading(true);
    setErrorMsg('');
    try {
      const detail = await hubRequest<ResourceDetail>(
        `/classroom-hub/classes/${targetCid}/resources/${rid}`,
      );
      setViewingResource(detail);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : '无法打开课件预览');
    } finally {
      setViewerLoading(false);
    }
  }, []);

  useEffect(() => {
    const deepResId = searchParams.get('resourceId');
    if (cid && deepResId) {
      setActiveTab('resources');
      void openResourceViewer(cid, deepResId);
      const next = new URLSearchParams(searchParams);
      next.delete('resourceId');
      setSearchParams(next, { replace: true });
    }
  }, [cid, searchParams, openResourceViewer, setSearchParams]);

  // Flatten crimes & cases for convenient selectors
  const selectedChapterCrimes = useMemo(() => {
    const chId = packModalOpen ? pickChapterId : pptChapterId;
    if (!courseCatalog || !chId) return [];
    const ch = courseCatalog.chapters.find((c) => c.id === chId);
    if (!ch) return [];
    return ch.crime_groups.flatMap((g) => g.crimes);
  }, [courseCatalog, packModalOpen, pickChapterId, pptChapterId]);

  const allCasesFlat = useMemo(() => {
    if (!caseCatalog) return [];
    return caseCatalog.chapters.flatMap((ch) =>
      ch.cases.map((cs) => ({
        ...cs,
        chapter_label: `第${ch.number}章 ${ch.title}`,
      })),
    );
  }, [caseCatalog]);

  // ---- Handlers: Class CRUD & Invitations ----
  function openCreateClass() {
    setEditingClass(null);
    setClsTitle('');
    setClsDate(new Date().toISOString().slice(0, 10));
    setClsDesc('');
    setClassModalOpen(true);
  }

  function openEditClass() {
    if (!roomDetail) return;
    setEditingClass(roomDetail);
    setClsTitle(roomDetail.title);
    setClsDate(roomDetail.established_on || new Date().toISOString().slice(0, 10));
    setClsDesc(roomDetail.description || '');
    setClassModalOpen(true);
  }

  async function saveClassForm(e: FormEvent) {
    e.preventDefault();
    setClsSaving(true);
    setErrorMsg('');
    try {
      if (editingClass) {
        await hubRequest(`/classroom-hub/classes/${editingClass.id}`, {
          method: 'PUT',
          body: { title: clsTitle, established_on: clsDate, description: clsDesc },
        });
        setBannerMsg(`班级「${clsTitle}」信息已更新。`);
        await loadClassesAndInvites();
        await loadActiveClassroom(editingClass.id);
      } else {
        const created = await hubRequest<ClassSummary>('/classroom-hub/classes', {
          method: 'POST',
          body: { title: clsTitle, established_on: clsDate, description: clsDesc },
        });
        setBannerMsg(`新班级「${created.title}」已设立（课堂号：${created.code}）。`);
        await loadClassesAndInvites();
        setCid(created.id);
      }
      setClassModalOpen(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '保存班级失败');
    } finally {
      setClsSaving(false);
    }
  }

  async function handleDeleteClass() {
    if (!roomDetail) return;
    Modal.confirm({
      title: `确认删除班级「${roomDetail.title}」？`,
      content: '删除后该班级的课件资源、消息记录与任务包统计将一并移除且不可恢复。',
      okText: '确认删除',
      okButtonProps: { danger: true },
      cancelText: '取消',
      onOk: async () => {
        await hubRequest(`/classroom-hub/classes/${roomDetail.id}`, { method: 'DELETE' });
        setViewingResource(null);
        setCid('');
        setBannerMsg(`已删除班级「${roomDetail.title}」。`);
        await loadClassesAndInvites();
      },
    });
  }

  async function searchCandidates(qText = candidateQuery) {
    if (!cid) return;
    try {
      const list = await hubRequest<StudentCandidate[]>(
        `/classroom-hub/classes/${cid}/student-candidates?q=${encodeURIComponent(qText)}`,
      );
      setCandidates(list);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '检索学生失败');
    }
  }

  async function sendInvitations() {
    if (!cid || selectedStudentIds.length === 0) return;
    setInviting(true);
    try {
      const res = await hubRequest<{ invited_count: number }>(
        `/classroom-hub/classes/${cid}/invites`,
        {
          method: 'POST',
          body: { student_ids: selectedStudentIds, note: inviteNote },
        },
      );
      setBannerMsg(`已向 ${res.invited_count} 名学生发送入班邀请函。`);
      setSelectedStudentIds([]);
      setInviteNote('');
      setInviteModalOpen(false);
      await loadActiveClassroom(cid);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '发送邀请失败');
    } finally {
      setInviting(false);
    }
  }

  async function respondInvite(invId: string, accept: boolean) {
    try {
      const res = await hubRequest<{ status: string; class_id: string }>(
        `/classroom-hub/my-invites/${invId}/respond`,
        { method: 'POST', body: { accept } },
      );
      setBannerMsg(accept ? '已同意入班邀请，欢迎进入新课堂！' : '已婉拒该入班邀请。');
      await loadClassesAndInvites();
      if (accept && res.class_id) {
        setCid(res.class_id);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '处理邀请失败');
    }
  }

  async function handleJoinByCode(e: FormEvent) {
    e.preventDefault();
    if (!joinCode.trim()) return;
    setJoiningCode(true);
    setErrorMsg('');
    try {
      const res = await hubRequest<{ class_id: string }>('/classroom-hub/join-code', {
        method: 'POST',
        body: { code: joinCode.trim() },
      });
      setJoinCode('');
      setBannerMsg('已凭课堂号成功加入班级！');
      await loadClassesAndInvites();
      setCid(res.class_id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '加入班级失败');
    } finally {
      setJoiningCode(false);
    }
  }

  // ---- Handlers: Courseware Upload & In-Place Viewing ----
  async function handleUploadCourseware(e: FormEvent) {
    e.preventDefault();
    if (!cid || !uploadFile) return;
    setUploading(true);
    setErrorMsg('');
    try {
      const fd = new FormData();
      fd.append('file', uploadFile);
      fd.append('title', uploadTitle.trim());
      fd.append('description', uploadDesc.trim());
      const created = await hubRequest<{ id: string; title: string }>(
        `/classroom-hub/classes/${cid}/resources/upload`,
        { method: 'POST', body: fd },
      );
      setUploadModalOpen(false);
      setUploadFile(null);
      setUploadTitle('');
      setUploadDesc('');
      setBannerMsg(`课件《${created.title}》已上传至课堂资源总览，支持站内直接放映阅览！`);
      await loadActiveClassroom(cid);
      await openResourceViewer(cid, created.id);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '课件上传失败');
    } finally {
      setUploading(false);
    }
  }

  async function handleDeleteResource(rid: string) {
    if (!cid) return;
    await hubRequest(`/classroom-hub/classes/${cid}/resources/${rid}`, { method: 'DELETE' });
    if (viewingResource?.id === rid) setViewingResource(null);
    await loadActiveClassroom(cid);
  }

  // ---- Handlers: In-Platform Sub-Chat ----
  async function handleSendChat(e: FormEvent) {
    e.preventDefault();
    if (!cid || !chatInput.trim()) return;
    if (isTeacher && chatTargetMode === 'selected' && chatRecipientIds.length === 0) {
      setErrorMsg('请至少勾选一位要接收消息的学生，或切换为「全班群发」。');
      return;
    }
    setChatSending(true);
    setErrorMsg('');
    try {
      const recips = isTeacher
        ? chatTargetMode === 'selected'
          ? chatRecipientIds
          : []
        : chatTargetMode === 'all'
          ? ['__ALL__']
          : [];
      await hubRequest(`/classroom-hub/classes/${cid}/messages`, {
        method: 'POST',
        body: { recipient_ids: recips, content: chatInput.trim() },
      });
      setChatInput('');
      await loadActiveClassroom(cid);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '发送消息失败');
    } finally {
      setChatSending(false);
    }
  }

  async function handleSaveEditedMessage(mid: string) {
    if (!cid || !editingMsgContent.trim()) return;
    try {
      await hubRequest(`/classroom-hub/classes/${cid}/messages/${mid}`, {
        method: 'PUT',
        body: { content: editingMsgContent.trim() },
      });
      setEditingMsgId('');
      setEditingMsgContent('');
      await loadActiveClassroom(cid);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '修改消息失败');
    }
  }

  // ---- Handlers: Teaching Task Packages ----
  function addCrimeTaskToDraft() {
    if (!courseCatalog || !pickChapterId) return;
    const ch = courseCatalog.chapters.find((c) => c.id === pickChapterId);
    if (!ch) return;
    if (pickCrimeId) {
      const crime = ch.crime_groups.flatMap((g) => g.crimes).find((c) => c.id === pickCrimeId);
      if (!crime) return;
      setDraftItems((prev) => [
        ...prev,
        {
          id: `crime_${Date.now()}_${prev.length}`,
          kind: 'crime_read',
          title: `精读个罪：${crime.name}`,
          subtitle: `第${ch.number}章 ${ch.title} · ${crime.article_label || '分则专题'}`,
          target_route: `/learn?chapter=${encodeURIComponent(ch.id)}&crime=${encodeURIComponent(crime.id)}`,
          external_url: '',
          ref_id: crime.id,
          meta: { chapter_id: ch.id, crime_id: crime.id },
        },
      ]);
    } else {
      setDraftItems((prev) => [
        ...prev,
        {
          id: `chapter_${Date.now()}_${prev.length}`,
          kind: 'crime_read',
          title: `研习大罪章节：第${ch.number}章 ${ch.title}`,
          subtitle: '通读本章核心个罪条文与专题精讲',
          target_route: `/learn?chapter=${encodeURIComponent(ch.id)}`,
          external_url: '',
          ref_id: ch.id,
          meta: { chapter_id: ch.id },
        },
      ]);
    }
  }

  function addCaseTaskToDraft() {
    const cs = allCasesFlat.find((x) => x.id === pickCaseId);
    if (!cs) return;
    if (pickCaseAsMoot) {
      setDraftItems((prev) => [
        ...prev,
        {
          id: `moot_${Date.now()}_${prev.length}`,
          kind: 'moot_court',
          title: `完成模拟法庭演练：${cs.title}`,
          subtitle: `${cs.chapter_label} · 任选公诉人或辩护人完成完整庭审`,
          target_route: `/courtroom?source=case&case_id=${encodeURIComponent(cs.id)}`,
          external_url: '',
          ref_id: cs.id,
          meta: { case_id: cs.id, source: 'case' },
        },
      ]);
    } else {
      setDraftItems((prev) => [
        ...prev,
        {
          id: `case_${Date.now()}_${prev.length}`,
          kind: 'case_read',
          title: `阅览典型案件：${cs.title}`,
          subtitle: cs.chapter_label,
          target_route: `/cases?chapter=${encodeURIComponent(cs.chapter_id)}&case=${encodeURIComponent(cs.id)}`,
          external_url: '',
          ref_id: cs.id,
          meta: { case_id: cs.id },
        },
      ]);
    }
  }

  function addStagedItemToDraft(st: StagedTeachingMaterial) {
    setDraftItems((prev) => [
      ...prev,
      {
        id: `staged_${Date.now()}_${prev.length}`,
        kind: st.kind,
        title: st.title,
        subtitle: st.subtitle,
        target_route: st.target_route || '',
        external_url: st.external_url || '',
        ref_id: st.id,
        meta: { summary: st.summary || '', title: st.title },
      },
    ]);
  }

  function addCustomLinkToDraft() {
    if (!customLinkTitle.trim()) return;
    setDraftItems((prev) => [
      ...prev,
      {
        id: `ext_${Date.now()}_${prev.length}`,
        kind: 'legal_source',
        title: customLinkTitle.trim(),
        subtitle: customLinkUrl.trim() || '法律检索文献 / 近期实务材料',
        target_route: `/sources?q=${encodeURIComponent(customLinkTitle.trim())}`,
        external_url: customLinkUrl.trim(),
        ref_id: '',
        meta: {},
      },
    ]);
    setCustomLinkTitle('');
    setCustomLinkUrl('');
  }

  function addCoursewareToDraft() {
    const res = resources.find((r) => r.id === pickResourceId);
    if (!res) return;
    setDraftItems((prev) => [
      ...prev,
      {
        id: `res_${Date.now()}_${prev.length}`,
        kind: 'courseware',
        title: `阅览课堂课件：${res.title}`,
        subtitle: `${RESOURCE_BADGES[res.kind] || '课件'} · ${res.filename}`,
        target_route: `/classes?classId=${cid}&resourceId=${res.id}`,
        external_url: '',
        ref_id: res.id,
        meta: { resource_id: res.id },
      },
    ]);
  }

  async function handleCreateTaskPack(e: FormEvent) {
    e.preventDefault();
    if (!cid || draftItems.length === 0) {
      setErrorMsg('教学任务包至少需要添加 1 项研习任务。');
      return;
    }
    setPackSaving(true);
    setErrorMsg('');
    try {
      await hubRequest(`/classroom-hub/classes/${cid}/task-packs`, {
        method: 'POST',
        body: {
          title: packTitle.trim(),
          description: packDesc.trim(),
          items: draftItems,
        },
      });
      setPackModalOpen(false);
      setPackTitle('');
      setPackDesc('');
      setDraftItems([]);
      setBannerMsg('教学任务包已发布至本班，学生完成后将自动向您回传私信反馈！');
      await loadActiveClassroom(cid);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '发布教学任务包失败');
    } finally {
      setPackSaving(false);
    }
  }

  async function handleToggleTaskItem(packId: string, itemId: string, completed: boolean) {
    if (!cid) return;
    try {
      const res = await hubRequest<{
        progress_pct: number;
        completed_all: boolean;
        auto_feedback_triggered: boolean;
      }>(`/classroom-hub/classes/${cid}/task-packs/${packId}/progress`, {
        method: 'POST',
        body: { item_id: itemId, completed },
      });
      if (res.auto_feedback_triggered) {
        setBannerMsg('恭喜！您已 100% 完成该教学任务包，系统已自动向任课教师私信发送完成反馈回执！');
      }
      await loadActiveClassroom(cid);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '更新进度失败');
    }
  }

  function executeTaskJump(item: TaskItem) {
    if (item.kind === 'courseware' && item.ref_id && cid) {
      setActiveTab('resources');
      void openResourceViewer(cid, item.ref_id);
      return;
    }
    if (item.kind === 'moot_court' && item.target_route === '/courtroom?source=live') {
      try {
        sessionStorage.setItem(
          'nwupl_live_courtroom_case',
          JSON.stringify({
            title: String(item.meta?.title || item.title),
            text: String(item.meta?.summary || item.title),
          }),
        );
      } catch {
        // ignore
      }
      navigate('/courtroom?source=live');
      return;
    }
    if (item.external_url && /^https?:\/\//i.test(item.external_url)) {
      window.open(item.external_url, '_blank', 'noopener,noreferrer');
      return;
    }
    if (item.target_route) {
      navigate(item.target_route);
    }
  }

  // ---- Handlers: AI PPT Generator ----
  async function handleGenerateAiPpt(e: FormEvent) {
    e.preventDefault();
    setPptGenerating(true);
    setErrorMsg('');
    try {
      const trayMaterials = stagedTray
        .filter((t) => pptSelectedTrayIds.includes(t.id))
        .map((t) => `${t.title}（${t.subtitle}）`);
      const customLines = pptCustomMaterial
        .split('\n')
        .map((s) => s.trim())
        .filter(Boolean);

      const created = await hubRequest<AiPptRecord>('/classroom-hub/ai-ppts/generate', {
        method: 'POST',
        body: {
          chapter_id: pptChapterId,
          crime_id: pptCrimeId,
          topic_label: pptTopic,
          case_id: pptCaseId,
          case_summary: pptCaseSummary,
          legal_materials: [...trayMaterials, ...customLines].slice(0, 10),
          teaching_goal: pptGoal,
        },
      });
      setAiPpts((prev) => [created, ...prev]);
      setPreviewAiPpt(created);
      setBannerMsg(`AI 教学与任务课件《${created.title}》已生成，可在下方就地放映阅览，并选择采用或删除！`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '生成 AI 课件失败');
    } finally {
      setPptGenerating(false);
    }
  }

  async function handleAdoptAiPpt(ppt: AiPptRecord, mode: 'publish_resource' | 'add_to_task_pack') {
    if (!cid) {
      setErrorMsg('请先设立或选择一个目标班级后再采用发布。');
      return;
    }
    setAdoptingId(ppt.id);
    setErrorMsg('');
    try {
      await hubRequest(`/classroom-hub/ai-ppts/${ppt.id}/adopt`, {
        method: 'POST',
        body: { class_id: cid, mode },
      });
      setAiPpts((prev) => prev.map((x) => (x.id === ppt.id ? { ...x, status: 'adopted' } : x)));
      setBannerMsg(
        mode === 'add_to_task_pack'
          ? `已采用《${ppt.title}》，同步发布至课堂资源并生成配套教学任务包要求学生阅览！`
          : `已采用《${ppt.title}》并直接发布至本班「课堂资源总览」，学生可立即放映与下载！`,
      );
      await loadActiveClassroom(cid);
      setActiveTab(mode === 'add_to_task_pack' ? 'packs' : 'resources');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : '采用课件失败');
    } finally {
      setAdoptingId('');
    }
  }

  async function handleDeleteAiPpt(pptId: string) {
    await hubRequest(`/classroom-hub/ai-ppts/${pptId}`, { method: 'DELETE' });
    setAiPpts((prev) => {
      const next = prev.filter((p) => p.id !== pptId);
      if (previewAiPpt?.id === pptId) setPreviewAiPpt(next[0] || null);
      return next;
    });
    setBannerMsg('已删除该份 AI 课件草稿。');
  }

  return (
    <section className="study-page codex-classroom-page">
      {/* Top Page Plaque */}
      <div className="codex-cls-header">
        <div>
          <span className="codex-seal-tag">{isTeacher ? '杏坛讲席 · 教师端' : '杏坛修业 · 学生端'}</span>
          <h1>{isTeacher ? '班级管理与师生互动中心' : '我的班级 · 课件放映与任务研习'}</h1>
        </div>
        <Space wrap>
          {isTeacher ? (
            <>
              <Button type="primary" onClick={openCreateClass}>
                + 设立新班级
              </Button>
              <Button onClick={() => setActiveTab('aippt')}>AI 生成教学课件 (PPT)</Button>
            </>
          ) : (
            <form className="codex-join-code-bar" onSubmit={handleJoinByCode}>
              <Input
                placeholder="输入 10 位课堂号入班"
                value={joinCode}
                maxLength={12}
                onChange={(e) => setJoinCode(e.target.value)}
                style={{ width: 185 }}
              />
              <Button htmlType="submit" type="primary" loading={joiningCode}>
                凭码加入班级
              </Button>
            </form>
          )}
        </Space>
      </div>

      {bannerMsg && (
        <Alert
          type="success"
          message={bannerMsg}
          closable
          onClose={() => setBannerMsg('')}
          style={{ marginBottom: 14 }}
        />
      )}
      {errorMsg && (
        <Alert
          type="error"
          message={errorMsg}
          closable
          onClose={() => setErrorMsg('')}
          style={{ marginBottom: 14 }}
        />
      )}

      {/* STUDENT PENDING INVITATIONS BANNER */}
      {!isTeacher && myInvites.length > 0 && (
        <Card className="codex-invite-scroll" title={`收到入班邀请函（${myInvites.length} 封）`}>
          <div className="codex-invite-list">
            {myInvites.map((inv) => (
              <div key={inv.id} className="codex-invite-item">
                <div>
                  <div className="inv-headline">
                    <Tag>入班邀请</Tag>
                    <strong>{inv.class_title}</strong>
                    <span>任课教师：{inv.teacher_name}</span>
                    {inv.established_on && <small>设立于 {inv.established_on}</small>}
                  </div>
                  {inv.class_description && <p className="inv-desc">{inv.class_description}</p>}
                  {inv.note && <p className="inv-note">教师寄语：「{inv.note}」</p>}
                </div>
                <Space>
                  <Button type="primary" onClick={() => void respondInvite(inv.id, true)}>
                    同意加入班级
                  </Button>
                  <Button onClick={() => void respondInvite(inv.id, false)}>暂不加入</Button>
                </Space>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* CLASS SWITCHER BAMBOO SLIPS */}
      {classes.length > 0 ? (
        <div className="codex-class-switcher" role="tablist" aria-label="已加入的班级列表">
          {classes.map((c) => (
            <button
              key={c.id}
              type="button"
              className={`codex-class-slip ${c.id === cid ? 'active' : ''}`}
              onClick={() => {
                setCid(c.id);
                setViewingResource(null);
              }}
            >
              <strong>{c.title}</strong>
              <small>
                {c.member_count} 人 · {c.resource_count} 份课件 · {c.pack_count} 个任务包
              </small>
            </button>
          ))}
        </div>
      ) : (
        <Card>
          <Empty
            description={
              isTeacher
                ? '您尚未设立班级，点击右上角「设立新班级」即可开启课堂互动与AI课件生成'
                : '您暂未加入任何班级，可在上方同意教师发来的邀请函或输入课堂号加入'
            }
          />
        </Card>
      )}

      {/* ACTIVE CLASSROOM METADATA CARD */}
      {roomDetail && (
        <Card
          className="codex-room-meta-card"
          title={
            <div className="room-meta-title">
              <span>{roomDetail.title}</span>
              <Tag>课堂号：{roomDetail.code}</Tag>
              {roomDetail.established_on && <Tag>设立时间：{roomDetail.established_on}</Tag>}
              <Tag>讲席教师：{roomDetail.teacher_name}</Tag>
              <Tag>在籍学子：{members.length} 人</Tag>
            </div>
          }
          extra={
            isTeacher && (
              <Space wrap size={6}>
                <Button
                  size="small"
                  type="primary"
                  ghost
                  onClick={() => {
                    setInviteModalOpen(true);
                    void searchCandidates('');
                  }}
                >
                  邀请学生入班 / 名册（{members.length}）
                </Button>
                <Button size="small" onClick={openEditClass}>
                  修改班级信息
                </Button>
                <Button size="small" danger onClick={handleDeleteClass}>
                  删除班级
                </Button>
              </Space>
            )
          }
        >
          <p className="room-meta-desc">
            {roomDetail.description || '本班级围绕刑法分论核心罪名、权威判例与模拟法庭开展互动教学。'}
          </p>
        </Card>
      )}

      {/* SUB-NAVIGATION TABS */}
      {(roomDetail || (isTeacher && activeTab === 'aippt')) && (
        <div className="codex-subtabs" role="tablist">
          {roomDetail && (
            <>
              <button
                type="button"
                className={activeTab === 'resources' ? 'active' : ''}
                onClick={() => setActiveTab('resources')}
              >
                壹 · 课堂资源总览与放映（{resources.length}）
              </button>
              <button
                type="button"
                className={activeTab === 'packs' ? 'active' : ''}
                onClick={() => setActiveTab('packs')}
              >
                贰 · 教学任务包（{taskPacks.length}）
              </button>
              <button
                type="button"
                className={activeTab === 'chat' ? 'active' : ''}
                onClick={() => setActiveTab('chat')}
              >
                叁 · 课堂消息互动（{messages.length}）
              </button>
              {isTeacher && (
                <button
                  type="button"
                  className={activeTab === 'stats' ? 'active' : ''}
                  onClick={() => setActiveTab('stats')}
                >
                  肆 · 任务完成统计
                </button>
              )}
            </>
          )}
          {isTeacher && (
            <button
              type="button"
              className={activeTab === 'aippt' ? 'active' : ''}
              onClick={() => setActiveTab('aippt')}
            >
              伍 · AI 教学+任务 PPT 生成（{aiPpts.length}）
            </button>
          )}
        </div>
      )}

      {/* =====================================================================
          TAB 1: 课堂资源总览 + 站内 PPT/Word/PDF 就地放映器
         ===================================================================== */}
      {roomDetail && activeTab === 'resources' && (
        <div className="codex-tab-pane">
          {viewerLoading && (
            <Card style={{ marginBottom: 14 }}>
              <Spin /> <span style={{ marginLeft: 8 }}>正在展卷载入课件内容…</span>
            </Card>
          )}

          {viewingResource && !viewerLoading && (
            <div style={{ marginBottom: 18 }}>
              <InAppFileViewer
                title={viewingResource.title}
                kind={viewingResource.kind}
                filename={viewingResource.filename}
                payload={viewingResource.preview_payload}
                rawUrl={`/api/v1/classroom-hub/classes/${cid}/resources/${viewingResource.id}/raw`}
                downloadUrl={`/api/v1/classroom-hub/classes/${cid}/resources/${viewingResource.id}/raw?download=1`}
                onClose={() => setViewingResource(null)}
              />
            </div>
          )}

          <Card
            title="课堂资源总览（支持站内直接阅览与幻灯就地放映）"
            extra={
              isTeacher && (
                <Space>
                  <Button type="primary" onClick={() => setUploadModalOpen(true)}>
                    + 上传发送课件（PPT / Word / PDF）
                  </Button>
                  <Button onClick={() => setActiveTab('aippt')}>AI 生成教学 PPT</Button>
                </Space>
              )
            }
          >
            {resources.length === 0 ? (
              <Empty description="当前课堂暂未发布课件资源" />
            ) : (
              <div className="codex-resource-grid">
                {resources.map((res) => {
                  const isViewing = viewingResource?.id === res.id;
                  return (
                    <article
                      key={res.id}
                      className={`codex-resource-card ${isViewing ? 'is-active' : ''}`}
                    >
                      <div className="res-card-top">
                        <Tag>{RESOURCE_BADGES[res.kind] || res.kind}</Tag>
                        <span className="res-unit">
                          {res.kind === 'ppt' || res.kind === 'ai_ppt'
                            ? `${res.unit_count} 页幻灯`
                            : res.kind === 'pdf'
                              ? `${res.unit_count} 页原卷`
                              : `${res.unit_count} 节篇章`}
                        </span>
                      </div>
                      <h3>{res.title}</h3>
                      {res.description && <p>{res.description}</p>}
                      <div className="res-meta">
                        <span>{res.filename}</span>
                        <span>{new Date(res.created_at).toLocaleDateString('zh-CN')}</span>
                      </div>
                      <div className="res-actions">
                        <Button
                          type="primary"
                          size="small"
                          onClick={() => void openResourceViewer(cid, res.id)}
                        >
                          {res.kind === 'ppt' || res.kind === 'ai_ppt'
                            ? '就地放映观看 ▶'
                            : '站内直接阅览 📖'}
                        </Button>
                        <a
                          href={`/api/v1/classroom-hub/classes/${cid}/resources/${res.id}/raw?download=1`}
                          target="_blank"
                          rel="noreferrer"
                        >
                          <Button size="small">下载</Button>
                        </a>
                        {isTeacher && (
                          <Button
                            size="small"
                            danger
                            onClick={() => void handleDeleteResource(res.id)}
                          >
                            移除
                          </Button>
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* =====================================================================
          TAB 2: 教学任务包（教师自由编撰 / 学生打卡进度与 100% 自动私信回传）
         ===================================================================== */}
      {roomDetail && activeTab === 'packs' && (
        <div className="codex-tab-pane">
          <Card
            title="课堂教学任务包"
            extra={
              isTeacher && (
                <Button type="primary" onClick={() => setPackModalOpen(true)}>
                  + 自由编撰并发布教学任务包
                </Button>
              )
            }
          >
            {taskPacks.length === 0 ? (
              <Empty
                description={
                  isTeacher
                    ? '尚未发布教学任务包，可组合罪名学习、典案阅览、法律检索文献与模拟法庭任务发布给学生'
                    : '教师暂未在本班发布教学任务包'
                }
              />
            ) : (
              <div className="codex-pack-list">
                {taskPacks.map((pack) => {
                  const doneSet = new Set(pack.completed_item_ids || []);
                  return (
                    <article key={pack.id} className="codex-pack-card">
                      <div className="pack-card-header">
                        <div>
                          <div className="pack-title-row">
                            <h3>{pack.title}</h3>
                            <Tag>共 {pack.items.length} 项任务</Tag>
                            {!isTeacher && pack.completed_all && (
                              <span className="codex-cinnabar-done-stamp">
                                已圆满完成 · 已自动私信回传教师
                              </span>
                            )}
                          </div>
                          {pack.description && <p className="pack-desc">{pack.description}</p>}
                        </div>

                        {isTeacher ? (
                          <Space>
                            <Tag>
                              已完成学生：{pack.completed_student_count ?? 0} / {pack.member_count ?? 0} 人（均度{' '}
                              {pack.avg_progress_pct ?? 0}%）
                            </Tag>
                            <Button size="small" onClick={() => setActiveTab('stats')}>
                              查看明细统计
                            </Button>
                            <Button
                              size="small"
                              danger
                              onClick={async () => {
                                await hubRequest(
                                  `/classroom-hub/classes/${cid}/task-packs/${pack.id}`,
                                  { method: 'DELETE' },
                                );
                                await loadActiveClassroom(cid);
                              }}
                            >
                              删除
                            </Button>
                          </Space>
                        ) : (
                          <div className="pack-student-progress">
                            <span>
                              完成进度：{pack.completed_count ?? 0} / {pack.total_count}
                            </span>
                            <Progress
                              percent={pack.progress_pct ?? 0}
                              size="small"
                              strokeColor="#9e271e"
                            />
                          </div>
                        )}
                      </div>

                      <div className="pack-items-table">
                        {pack.items.map((item, idx) => {
                          const isDone = doneSet.has(item.id);
                          return (
                            <div
                              key={item.id || idx}
                              className={`pack-item-row ${isDone ? 'is-done' : ''}`}
                            >
                              <div className="pack-item-left">
                                {!isTeacher && (
                                  <Checkbox
                                    checked={isDone}
                                    onChange={(e) =>
                                      void handleToggleTaskItem(pack.id, item.id, e.target.checked)
                                    }
                                  />
                                )}
                                <Tag>{KIND_LABELS[item.kind] || item.kind}</Tag>
                                <div>
                                  <strong>{item.title}</strong>
                                  {item.subtitle && <small>{item.subtitle}</small>}
                                </div>
                              </div>

                              <Space size={8}>
                                <Button
                                  size="small"
                                  type="primary"
                                  ghost
                                  onClick={() => executeTaskJump(item)}
                                >
                                  {item.kind === 'courseware'
                                    ? '就地放映阅览 ▶'
                                    : item.kind === 'moot_court'
                                      ? '前往模拟法庭 ↗'
                                      : item.external_url
                                        ? '打开检索材料 ↗'
                                        : '前往研习 ↗'}
                                </Button>
                                {!isTeacher && (
                                  <Button
                                    size="small"
                                    type={isDone ? 'default' : 'primary'}
                                    onClick={() =>
                                      void handleToggleTaskItem(pack.id, item.id, !isDone)
                                    }
                                  >
                                    {isDone ? '✓ 已完成' : '打卡完成'}
                                  </Button>
                                )}
                              </Space>
                            </div>
                          );
                        })}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* =====================================================================
          TAB 3: 课堂消息互动（子聊天：群发 / 批量选学生 / 单发 / 可编辑消息）
         ===================================================================== */}
      {roomDetail && activeTab === 'chat' && (
        <div className="codex-tab-pane">
          <Card title="课堂消息互动（平台内师生子聊天与自动完成回执）">
            <div className="codex-chat-stream">
              {messages.length === 0 ? (
                <Empty description="暂无课堂互动消息，可在下方编辑发送" />
              ) : (
                messages.map((m) => {
                  const isMine = m.sender_id === userId;
                  const isFeedback = m.msg_type === 'task_feedback';
                  const isEditing = editingMsgId === m.id;
                  return (
                    <div
                      key={m.id}
                      className={`codex-chat-item ${isMine ? 'mine' : ''} ${isFeedback ? 'is-feedback' : ''}`}
                    >
                      <div className="chat-item-meta">
                        <strong>
                          {m.sender_name}（{m.sender_role === 'teacher' ? '教师' : '学生'}）
                        </strong>
                        {m.recipient_id ? (
                          <Tag>
                            {isFeedback ? '任务完成自动私信回执' : `私信 → ${m.recipient_name || '指定成员'}`}
                          </Tag>
                        ) : (
                          <Tag>全班公告/群聊</Tag>
                        )}
                        <span className="chat-time">
                          {new Date(m.created_at).toLocaleString('zh-CN')}
                          {m.edited_at && '（已编辑）'}
                        </span>
                      </div>

                      {isEditing ? (
                        <div className="chat-edit-box">
                          <Input.TextArea
                            rows={2}
                            value={editingMsgContent}
                            onChange={(e) => setEditingMsgContent(e.target.value)}
                          />
                          <Space style={{ marginTop: 6 }}>
                            <Button
                              size="small"
                              type="primary"
                              onClick={() => void handleSaveEditedMessage(m.id)}
                            >
                              保存修改
                            </Button>
                            <Button size="small" onClick={() => setEditingMsgId('')}>
                              取消
                            </Button>
                          </Space>
                        </div>
                      ) : (
                        <div className="chat-item-bubble">{m.content}</div>
                      )}

                      {isMine && !isFeedback && !isEditing && (
                        <div className="chat-item-actions">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingMsgId(m.id);
                              setEditingMsgContent(m.content);
                            }}
                          >
                            编辑内容
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>

            <form className="codex-chat-composer" onSubmit={handleSendChat}>
              <div className="chat-target-bar">
                {isTeacher ? (
                  <>
                    <span>发送对象：</span>
                    <Select
                      size="small"
                      value={chatTargetMode}
                      onChange={(v) => setChatTargetMode(v)}
                      style={{ width: 200 }}
                      options={[
                        { value: 'all', label: '全班全体学生（公告群发）' },
                        { value: 'selected', label: '批量勾选 / 单独指定学生' },
                      ]}
                    />
                    {chatTargetMode === 'selected' && (
                      <Select
                        mode="multiple"
                        size="small"
                        placeholder="勾选一位或多位接收消息的学生"
                        value={chatRecipientIds}
                        onChange={setChatRecipientIds}
                        style={{ flex: 1, minWidth: 240 }}
                        options={members.map((m) => ({ value: m.id, label: m.display_name }))}
                      />
                    )}
                  </>
                ) : (
                  <>
                    <span>发送渠道：</span>
                    <Select
                      size="small"
                      value={chatTargetMode}
                      onChange={(v) => setChatTargetMode(v)}
                      style={{ width: 220 }}
                      options={[
                        { value: 'selected', label: `私信任课教师（${roomDetail.teacher_name}）` },
                        { value: 'all', label: '班级公共讨论区' },
                      ]}
                    />
                  </>
                )}
              </div>

              <div className="chat-input-row">
                <Input.TextArea
                  rows={2}
                  placeholder="在此编撰课堂消息、学习答疑或个性化指导意见…"
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                />
                <Button
                  htmlType="submit"
                  type="primary"
                  loading={chatSending}
                  disabled={!chatInput.trim()}
                >
                  发送消息
                </Button>
              </div>
            </form>
          </Card>
        </div>
      )}

      {/* =====================================================================
          TAB 4 (TEACHER ONLY): 教学任务完成情况统计子栏目
         ===================================================================== */}
      {isTeacher && roomDetail && activeTab === 'stats' && (
        <div className="codex-tab-pane">
          <Card title="本班教学任务包完成情况统计">
            {packStats.length === 0 ? (
              <Empty description="暂未发布教学任务包，发布后可在此实时查看全班每位学生的完成统计" />
            ) : (
              <div className="codex-stats-list">
                {packStats.map((ps) => (
                  <div key={ps.pack_id} className="codex-stat-block">
                    <div className="stat-block-head">
                      <div>
                        <h3>{ps.title}</h3>
                        <small>
                          共 {ps.total_items} 项任务 · 全班 {ps.total_students} 人 · 已全部完成{' '}
                          <strong>{ps.completed_students}</strong> 人（达标率 {ps.completion_rate}%）
                        </small>
                      </div>
                      <div style={{ width: 200 }}>
                        <Progress percent={ps.completion_rate} strokeColor="#9e271e" />
                      </div>
                    </div>

                    {ps.students.length === 0 ? (
                      <p className="quiet">班级暂无已加入学生。</p>
                    ) : (
                      <table className="codex-stat-table">
                        <thead>
                          <tr>
                            <th>学生姓名</th>
                            <th>完成项数</th>
                            <th>完成进度</th>
                            <th>自动反馈状态</th>
                            <th>最近更新时间</th>
                          </tr>
                        </thead>
                        <tbody>
                          {ps.students.map((st) => (
                            <tr key={st.student_id}>
                              <td><strong>{st.display_name}</strong></td>
                              <td>
                                {st.completed_count} / {st.total_count}
                              </td>
                              <td style={{ width: 200 }}>
                                <Progress
                                  percent={st.progress_pct}
                                  size="small"
                                  strokeColor={st.completed_all ? '#2e6b3e' : '#9e271e'}
                                />
                              </td>
                              <td>
                                {st.completed_all ? (
                                  <Tag>已圆满完成 · 已回传</Tag>
                                ) : st.completed_count > 0 ? (
                                  <Tag>研习进行中</Tag>
                                ) : (
                                  <Tag>待开始</Tag>
                                )}
                              </td>
                              <td>
                                {st.updated_at
                                  ? new Date(st.updated_at).toLocaleString('zh-CN')
                                  : '—'}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      {/* =====================================================================
          TAB 5 (TEACHER ONLY): AI 教学+教学任务 PPT 生成、预览、采用与删除
         ===================================================================== */}
      {isTeacher && activeTab === 'aippt' && (
        <div className="codex-tab-pane">
          <Card title="AI 辅助生成「教学精讲 + 教学任务」PPT 课件">
            <form className="codex-aippt-form" onSubmit={handleGenerateAiPpt}>
              <div className="codex-two-col-grid">
                <div>
                  <label>1. 选择刑法分论大罪（章节）</label>
                  <Select
                    allowClear
                    placeholder="选择分论章节"
                    value={pptChapterId || undefined}
                    onChange={(v) => {
                      setPptChapterId(v || '');
                      setPptCrimeId('');
                    }}
                    style={{ width: '100%' }}
                    options={(courseCatalog?.chapters || []).map((ch) => ({
                      value: ch.id,
                      label: `第${ch.number}章 ${ch.title}`,
                    }))}
                  />
                </div>
                <div>
                  <label>2. 选择具体个罪（或留空按整章生成）</label>
                  <Select
                    allowClear
                    showSearch
                    optionFilterProp="label"
                    placeholder="选择具体个罪专题"
                    value={pptCrimeId || undefined}
                    onChange={(v) => setPptCrimeId(v || '')}
                    style={{ width: '100%' }}
                    options={selectedChapterCrimes.map((c) => ({
                      value: c.id,
                      label: `${c.name}${c.article_label ? `（${c.article_label}）` : ''}`,
                    }))}
                  />
                </div>
              </div>

              <div className="codex-two-col-grid">
                <div>
                  <label>3. 结合平台收录典型案例（可选）</label>
                  <Select
                    allowClear
                    showSearch
                    optionFilterProp="label"
                    placeholder="选择关联教学案例"
                    value={pptCaseId || undefined}
                    onChange={(v) => setPptCaseId(v || '')}
                    style={{ width: '100%' }}
                    options={allCasesFlat.map((cs) => ({
                      value: cs.id,
                      label: `${cs.title}（${cs.chapter_label}）`,
                    }))}
                  />
                </div>
                <div>
                  <label>自定义专题名称（可选）</label>
                  <Input
                    placeholder="如未选上方个罪，可填写自定义专题名"
                    value={pptTopic}
                    onChange={(e) => setPptTopic(e.target.value)}
                    style={{ marginBottom: 8 }}
                  />
                  <label>补充教学要求（可选）</label>
                  <Input
                    placeholder="例如：重点辨析电信网络诈骗与帮信罪界限，布置模拟法庭控辩任务"
                    value={pptGoal}
                    onChange={(e) => setPptGoal(e.target.value)}
                  />
                </div>
              </div>

              <div>
                <label>4. 结合近期新发案情摘要（可选，可从「案例分析」复制或直接填写）</label>
                <Input.TextArea
                  rows={2}
                  placeholder="输入案件事实争议点或近期实务案例摘要…"
                  value={pptCaseSummary}
                  onChange={(e) => setPptCaseSummary(e.target.value)}
                />
              </div>

              {stagedTray.length > 0 && (
                <div className="codex-tray-box">
                  <label>5. 勾选从「法律检索 / 案例分析」收集的法规文献或近期案例素材：</label>
                  <Checkbox.Group
                    value={pptSelectedTrayIds}
                    onChange={(vals) => setPptSelectedTrayIds(vals as string[])}
                    options={stagedTray.map((t) => ({
                      value: t.id,
                      label: `${t.title}（${t.subtitle}）`,
                    }))}
                  />
                </div>
              )}

              <div>
                <label>补充检索法规 / 文献条目（可选，每行一条）</label>
                <Input.TextArea
                  rows={2}
                  placeholder="例如：《刑法修正案（十二）》行受贿并重条文 / 知网专题学术文献…"
                  value={pptCustomMaterial}
                  onChange={(e) => setPptCustomMaterial(e.target.value)}
                />
              </div>

              <div>
                <Button type="primary" htmlType="submit" loading={pptGenerating} size="large">
                  {pptGenerating ? '正在调用大模型编撰 8 页教学+任务 PPT…' : '立即生成教学+教学任务 PPT'}
                </Button>
              </div>
            </form>
          </Card>

          {aiPpts.length > 0 && (
            <Card title="已生成的 AI 教学课件列表（预览 · 采用入包 / 发布课堂 · 删除）" style={{ marginTop: 16 }}>
              <div className="codex-aippt-chips">
                {aiPpts.map((p) => (
                  <button
                    key={p.id}
                    type="button"
                    className={`codex-class-slip ${previewAiPpt?.id === p.id ? 'active' : ''}`}
                    onClick={() => setPreviewAiPpt(p)}
                  >
                    <strong>{p.title}</strong>
                    <small>
                      {p.slide_count} 页 · {p.status === 'adopted' ? '已采用发布' : '待审阅草稿'}
                    </small>
                  </button>
                ))}
              </div>

              {previewAiPpt && (
                <div style={{ marginTop: 14 }}>
                  <div className="codex-adopt-bar">
                    <div>
                      <strong>当前审阅课件：{previewAiPpt.title}</strong>
                      <span>（目标发布班级：{roomDetail ? roomDetail.title : '请先在上方设立/选择班级'}）</span>
                    </div>
                    <Space wrap>
                      <Button
                        type="primary"
                        loading={adoptingId === previewAiPpt.id}
                        onClick={() => void handleAdoptAiPpt(previewAiPpt, 'add_to_task_pack')}
                      >
                        ✓ 采用并加入教学任务包（要求学生阅览）
                      </Button>
                      <Button
                        loading={adoptingId === previewAiPpt.id}
                        onClick={() => void handleAdoptAiPpt(previewAiPpt, 'publish_resource')}
                      >
                        ✓ 采用并直接发布至课堂资源
                      </Button>
                      <a
                        href={`/api/v1/classroom-hub/ai-ppts/${previewAiPpt.id}/download`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        <Button>下载 .pptx</Button>
                      </a>
                      <Button danger onClick={() => void handleDeleteAiPpt(previewAiPpt.id)}>
                        删除弃用
                      </Button>
                    </Space>
                  </div>

                  <InAppFileViewer
                    title={previewAiPpt.title}
                    kind="ai_ppt"
                    filename={`${previewAiPpt.title}.pptx`}
                    payload={previewAiPpt.deck_payload}
                    downloadUrl={`/api/v1/classroom-hub/ai-ppts/${previewAiPpt.id}/download`}
                  />
                </div>
              )}
            </Card>
          )}
        </div>
      )}

      {/* =====================================================================
          MODALS: 1. 设立/编辑班级  2. 邀请学生与名册  3. 上传课件  4. 编撰教学任务包
         ===================================================================== */}
      <Modal
        open={classModalOpen}
        title={editingClass ? '修改班级信息' : '设立新班级'}
        onCancel={() => setClassModalOpen(false)}
        footer={null}
      >
        <form className="codex-modal-form" onSubmit={saveClassForm}>
          <label>班级名称（必填）</label>
          <Input
            required
            placeholder="例如：2026级刑法分论实验一班"
            value={clsTitle}
            maxLength={120}
            onChange={(e) => setClsTitle(e.target.value)}
          />
          <label>设立时间</label>
          <Input
            type="date"
            value={clsDate}
            onChange={(e) => setClsDate(e.target.value)}
          />
          <label>班级简介</label>
          <Input.TextArea
            rows={3}
            placeholder="填写班级教学目标、授课进度说明与实训安排…"
            value={clsDesc}
            maxLength={2000}
            onChange={(e) => setClsDesc(e.target.value)}
          />
          <Button type="primary" htmlType="submit" loading={clsSaving} block>
            {editingClass ? '保存修改' : '确认设立班级'}
          </Button>
        </form>
      </Modal>

      <Modal
        open={inviteModalOpen}
        title={`班级成员名册与入班邀请 · ${roomDetail?.title || ''}`}
        onCancel={() => setInviteModalOpen(false)}
        footer={null}
        width={680}
      >
        <div className="codex-modal-form">
          <h4>一、根据学生姓名 / 手机号 / 邮箱搜索并发送入班邀请</h4>
          <div style={{ display: 'flex', gap: 8 }}>
            <Input
              placeholder="输入学生姓名、11位手机号或邮箱检索…"
              value={candidateQuery}
              onChange={(e) => setCandidateQuery(e.target.value)}
              onPressEnter={() => void searchCandidates()}
            />
            <Button onClick={() => void searchCandidates()}>查找学生</Button>
          </div>

          <div className="codex-candidate-box">
            {candidates.length === 0 ? (
              <p className="quiet">暂未检索到匹配学生账号。</p>
            ) : (
              candidates.map((st) => (
                <label key={st.id} className="candidate-row">
                  <Checkbox
                    disabled={st.is_member}
                    checked={selectedStudentIds.includes(st.id)}
                    onChange={(e) =>
                      setSelectedStudentIds((prev) =>
                        e.target.checked ? [...prev, st.id] : prev.filter((x) => x !== st.id),
                      )
                    }
                  />
                  <span>
                    <strong>{st.display_name}</strong>
                    {st.phone && ` · 手机 ${st.phone}`}
                    {st.email && ` · 邮箱 ${st.email}`}
                  </span>
                  {st.is_member ? (
                    <Tag>已在班内</Tag>
                  ) : st.invite_status === 'pending' ? (
                    <Tag>已发邀请待同意</Tag>
                  ) : null}
                </label>
              ))
            )}
          </div>

          <Input
            placeholder="可选填邀请附言（如：请同学们本周五前加入课堂完成抢劫罪任务包）"
            value={inviteNote}
            onChange={(e) => setInviteNote(e.target.value)}
          />
          <Button
            type="primary"
            disabled={selectedStudentIds.length === 0}
            loading={inviting}
            onClick={() => void sendInvitations()}
          >
            向已选 {selectedStudentIds.length} 名学生发送入班邀请
          </Button>

          <hr className="codex-hr" />
          <h4>二、当前已入班学生名册（{members.length} 人）</h4>
          {members.length === 0 ? (
            <p className="quiet">暂无已加入学生（学生可在其班级界面同意邀请或输入课堂号 {roomDetail?.code} 加入）。</p>
          ) : (
            <div className="codex-roster-list">
              {members.map((m) => (
                <div key={m.id} className="roster-row">
                  <span>
                    <strong>{m.display_name}</strong>
                    {m.phone && ` · ${m.phone}`}
                    {m.email && ` · ${m.email}`}
                  </span>
                  <Button
                    size="small"
                    danger
                    onClick={async () => {
                      if (!cid) return;
                      await hubRequest(`/classroom-hub/classes/${cid}/members/${m.id}`, {
                        method: 'DELETE',
                      });
                      await loadActiveClassroom(cid);
                      await searchCandidates();
                    }}
                  >
                    移出班级
                  </Button>
                </div>
              ))}
            </div>
          )}

          {classInvites.length > 0 && (
            <>
              <h4>三、邀请记录</h4>
              <div className="codex-roster-list">
                {classInvites.map((inv) => (
                  <div key={inv.id} className="roster-row">
                    <span>{inv.student_name}</span>
                    <Tag>
                      {inv.status === 'accepted'
                        ? '已同意入班'
                        : inv.status === 'declined'
                          ? '已婉拒'
                          : '待学生同意'}
                    </Tag>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </Modal>

      <Modal
        open={uploadModalOpen}
        title="向班级发送课件资源（支持站内直接阅览与放映）"
        onCancel={() => setUploadModalOpen(false)}
        footer={null}
      >
        <form className="codex-modal-form" onSubmit={handleUploadCourseware}>
          <label>选择本地课件文件（支持 .pptx / .ppt / .docx / .doc / .pdf / .md / .txt）</label>
          <input
            type="file"
            accept=".pptx,.ppt,.docx,.doc,.pdf,.txt,.md"
            required
            onChange={(e) => {
              const f = e.target.files?.[0] || null;
              setUploadFile(f);
              if (f && !uploadTitle) {
                setUploadTitle(f.name.replace(/\.[^.]+$/, ''));
              }
            }}
          />
          <label>课件显示标题</label>
          <Input
            required
            placeholder="输入课件标题"
            value={uploadTitle}
            onChange={(e) => setUploadTitle(e.target.value)}
          />
          <label>课件导读说明（可选）</label>
          <Input.TextArea
            rows={2}
            placeholder="说明阅读重点或课堂讲授章节…"
            value={uploadDesc}
            onChange={(e) => setUploadDesc(e.target.value)}
          />
          <Button type="primary" htmlType="submit" loading={uploading} disabled={!uploadFile} block>
            上传并推送至全班资源总览
          </Button>
        </form>
      </Modal>

      <Modal
        open={packModalOpen}
        title="自由编撰课堂教学任务包（以下类型自由组合，至少添加 1 项）"
        onCancel={() => setPackModalOpen(false)}
        footer={null}
        width={780}
      >
        <form className="codex-modal-form" onSubmit={handleCreateTaskPack}>
          <div className="codex-two-col-grid">
            <div>
              <label>任务包标题（必填）</label>
              <Input
                required
                placeholder="例如：第六章 侵犯财产罪 · 抢劫与盗窃综合研习包"
                value={packTitle}
                onChange={(e) => setPackTitle(e.target.value)}
              />
            </div>
            <div>
              <label>任务包总说明（可选）</label>
              <Input
                placeholder="完成后系统将自动向教师端私信回传完成反馈"
                value={packDesc}
                onChange={(e) => setPackDesc(e.target.value)}
              />
            </div>
          </div>

          {/* Builder 1: Crime Study */}
          <div className="pack-builder-row">
            <strong>① 添加「罪名学习」大罪或个罪阅读任务：</strong>
            <div className="builder-controls">
              <Select
                placeholder="选择大罪（章节）"
                value={pickChapterId || undefined}
                onChange={(v) => {
                  setPickChapterId(v);
                  setPickCrimeId('');
                }}
                style={{ width: 220 }}
                options={(courseCatalog?.chapters || []).map((ch) => ({
                  value: ch.id,
                  label: `第${ch.number}章 ${ch.title}`,
                }))}
              />
              <Select
                allowClear
                showSearch
                optionFilterProp="label"
                placeholder="可选具体个罪（留空代表整章）"
                value={pickCrimeId || undefined}
                onChange={(v) => setPickCrimeId(v || '')}
                style={{ flex: 1, minWidth: 200 }}
                options={selectedChapterCrimes.map((c) => ({
                  value: c.id,
                  label: `${c.name}${c.article_label ? `（${c.article_label}）` : ''}`,
                }))}
              />
              <Button disabled={!pickChapterId} onClick={addCrimeTaskToDraft}>
                + 加入任务包
              </Button>
            </div>
          </div>

          {/* Builder 2: Case Reading OR Moot Court */}
          <div className="pack-builder-row">
            <strong>② 添加「案例资料」阅览任务 或 「模拟法庭」演练任务：</strong>
            <div className="builder-controls">
              <Select
                showSearch
                optionFilterProp="label"
                placeholder="选择教学案例"
                value={pickCaseId || undefined}
                onChange={setPickCaseId}
                style={{ flex: 1, minWidth: 240 }}
                options={allCasesFlat.map((cs) => ({
                  value: cs.id,
                  label: `${cs.title}（${cs.chapter_label}）`,
                }))}
              />
              <Select
                value={pickCaseAsMoot ? 'moot' : 'read'}
                onChange={(v) => setPickCaseAsMoot(v === 'moot')}
                style={{ width: 175 }}
                options={[
                  { value: 'read', label: '要求阅览该案件' },
                  { value: 'moot', label: '要求完成模拟法庭' },
                ]}
              />
              <Button disabled={!pickCaseId} onClick={addCaseTaskToDraft}>
                + 加入任务包
              </Button>
            </div>
          </div>

          {/* Builder 3: Staged External Legal Sources & Recent Cases */}
          <div className="pack-builder-row">
            <strong>③ 添加「法律检索文献 / 近期案件」跳转任务：</strong>
            {stagedTray.length > 0 && (
              <div className="staged-mini-list">
                {stagedTray.map((st) => (
                  <div key={st.id} className="staged-mini-item">
                    <span>
                      [{st.kind === 'moot_court' ? '模拟法庭' : '检索素材'}] {st.title}
                    </span>
                    <Space size={4}>
                      <Button size="small" onClick={() => addStagedItemToDraft(st)}>
                        + 加入
                      </Button>
                      <Button
                        size="small"
                        type="text"
                        onClick={() => setStagedTray(removeStagedMaterial(st.id))}
                      >
                        ✕
                      </Button>
                    </Space>
                  </div>
                ))}
              </div>
            )}
            <div className="builder-controls" style={{ marginTop: 6 }}>
              <Input
                placeholder="或手动填写检索文献 / 法规 / 近期案件标题"
                value={customLinkTitle}
                onChange={(e) => setCustomLinkTitle(e.target.value)}
                style={{ flex: 1 }}
              />
              <Input
                placeholder="可选填外部权威网址 https://..."
                value={customLinkUrl}
                onChange={(e) => setCustomLinkUrl(e.target.value)}
                style={{ width: 220 }}
              />
              <Button disabled={!customLinkTitle.trim()} onClick={addCustomLinkToDraft}>
                + 加入任务包
              </Button>
            </div>
          </div>

          {/* Builder 4: Classroom Courseware */}
          {resources.length > 0 && (
            <div className="pack-builder-row">
              <strong>④ 添加本班「课件（PPT / Word / PDF）」阅览任务：</strong>
              <div className="builder-controls">
                <Select
                  placeholder="选择已上传或 AI 采用的课堂课件"
                  value={pickResourceId || undefined}
                  onChange={setPickResourceId}
                  style={{ flex: 1 }}
                  options={resources.map((r) => ({
                    value: r.id,
                    label: `[${RESOURCE_BADGES[r.kind] || r.kind}] ${r.title}`,
                  }))}
                />
                <Button disabled={!pickResourceId} onClick={addCoursewareToDraft}>
                  + 加入任务包
                </Button>
              </div>
            </div>
          )}

          {/* Current Draft Items */}
          <div className="pack-draft-preview">
            <strong>已选入本任务包的任务清单（共 {draftItems.length} 项，至少 1 项）：</strong>
            {draftItems.length === 0 ? (
              <p className="quiet">请从上方任意类别添加至少 1 项任务。</p>
            ) : (
              draftItems.map((it, idx) => (
                <div key={it.id} className="draft-item-chip">
                  <span>
                    {idx + 1}. <Tag>{KIND_LABELS[it.kind]}</Tag> {it.title}
                  </span>
                  <Button
                    size="small"
                    type="text"
                    danger
                    onClick={() => setDraftItems((prev) => prev.filter((x) => x.id !== it.id))}
                  >
                    移除
                  </Button>
                </div>
              ))
            )}
          </div>

          <Button
            type="primary"
            htmlType="submit"
            loading={packSaving}
            disabled={draftItems.length === 0 || !packTitle.trim()}
            size="large"
            block
          >
            正式向全班发布教学任务包（共 {draftItems.length} 项）
          </Button>
        </form>
      </Modal>
    </section>
  );
}
