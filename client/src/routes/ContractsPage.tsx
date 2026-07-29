import KnowledgeBaseContent from "../components/knowledge-base/KnowledgeBaseContent";
import { useKnowledgeBasePage } from "../hooks/useKnowledgeBasePage";

const ContractsPage = () => {
  const page = useKnowledgeBasePage("contract");

  return (
    <KnowledgeBaseContent
      pageType="contract"
      rows={page.rows}
      activeFilter={page.activeFilter}
      page={page.page}
      pageSize={page.pageSize}
      totalPages={page.totalPages}
      totalItems={page.totalItems}
      isLoadingRows={page.isLoadingRows}
      loadError={page.loadError}
      isUploading={page.isUploading}
      uploadMessage={page.uploadMessage}
      uploadProgress={page.uploadProgress}
      uploadPhase={page.uploadPhase}
      dispatchingRowIds={page.dispatchingRowIds}
      offloadingRowIds={page.offloadingRowIds}
      deletingRowIds={page.deletingRowIds}
      fileInputRef={page.fileInputRef}
      onFilterChange={page.setActiveFilter}
      onPageChange={page.setPage}
      onPageSizeChange={page.setPageSize}
      onFilesSelected={page.handleFilesSelected}
      onOpenFilePicker={page.handleOpenFilePicker}
      onOpenIndexedRow={page.handleOpenIndexedRow}
      onDispatchRow={page.handleDispatchRow}
      onOffloadRow={page.handleOffloadRow}
      onDeleteRow={page.handleDeleteRow}
      onOpenChat={page.handleOpenChat}
      onOpenKnowledgeBase={page.handleOpenKnowledgeBase}
    />
  );
};

export default ContractsPage;
