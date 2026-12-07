'use client';

import { DragDropUpload } from '@/components/ui/drag-drop-upload';
import { useAuth } from '@clerk/nextjs';
import { useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { uploadDocument } from '@/lib/api';
import { invalidateDocumentQueries } from '@/lib/query-utils';

interface UploadModalProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function UploadModal({ open, onOpenChange }: UploadModalProps) {
  const { getToken } = useAuth();
  const queryClient = useQueryClient();

  const handleUpload = async (files: File[]) => {
    for (const file of files) {
      try {
        await uploadDocument(file, getToken);
        toast.success(`${file.name} uploaded successfully!`);
      } catch (error: any) {
        console.error('Upload failed:', error);
        toast.error(error.message || 'Upload failed. Please try again.');
      }
    }

    invalidateDocumentQueries(queryClient);
    onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-[500px]">
        <DialogHeader>
          <DialogTitle>Upload Document</DialogTitle>
          <DialogDescription>
            Upload compliance or safety documents. They will be automatically parsed and analyzed.
          </DialogDescription>
        </DialogHeader>
        
        <div className="py-4">
          <DragDropUpload 
            onFilesSelected={() => {}} 
            onUpload={handleUpload}
            maxFiles={5}
            accept={{
              'application/pdf': ['.pdf'],
              'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ['.docx'],
              'text/plain': ['.txt'],
            }}
          />
        </div>
      </DialogContent>
    </Dialog>
  );
}
